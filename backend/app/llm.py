"""Model access with fallbacks. Each call tries the next key or provider if one fails."""

import json
import logging
import time
from itertools import count

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.runnables import Runnable, RunnableLambda
from langchain_groq import ChatGroq
from langchain_nvidia_ai_endpoints import ChatNVIDIA
from pydantic import BaseModel

from app import audit
from app.config import get_settings, split_keys


_turn = count()
RETRY_WAIT_SECONDS = 20
log = logging.getLogger("scout")
# Plain names for the audit view.
TASKS = {"Assessment": "Read the request", "TitlePlan": "Planned job titles", "Relevance": "Judged which titles match",
         "BatchSkills": "Read skills from ads", "SkillGroups": "Grouped wordings of the same skill",
         "PayReports": "Read pay figures from web pages", "Narrative": "Wrote the summary",
         "PostText": "Draft a job post"}


class LLMUnavailable(RuntimeError):
    pass


def _groq_models() -> list[ChatGroq]:
    """One model per key, starting from a different key each time to spread the per-minute limit."""
    settings = get_settings()
    keys = split_keys(settings.groq_api_keys)
    start = next(_turn) % len(keys) if keys else 0
    return [
        ChatGroq(model=settings.groq_model, api_key=key, temperature=0, reasoning_effort="low",
                 max_retries=0, timeout=60)
        for key in keys[start:] + keys[:start]
    ]


def _nvidia_models() -> list[ChatNVIDIA]:
    settings = get_settings()
    return [
        ChatNVIDIA(model=settings.nvidia_model, api_key=key, temperature=0, max_completion_tokens=4096)
        for key in split_keys(settings.nvidia_api_keys)
    ]


def _chain(runnables: list[Runnable]) -> Runnable:
    if not runnables:
        raise LLMUnavailable("No LLM API key is configured")
    return runnables[0].with_fallbacks(runnables[1:])


def _parse(schema: type[BaseModel]) -> RunnableLambda:
    """NVIDIA rejects structured-output requests, so its JSON reply is validated with Pydantic here."""
    def parse(message):
        text = str(message.content)
        return schema.model_validate_json(text[text.find("{"): text.rfind("}") + 1])

    return RunnableLambda(parse)


def structured(schema: type[BaseModel], system: str, user: str):
    """Ask for output matching a Pydantic schema: Groq first, NVIDIA if every Groq key fails."""
    messages = [SystemMessage(system), HumanMessage(user)]
    # Only NVIDIA gets the schema in the prompt: on Groq it made skill extraction return empty lists.
    spelled_out = f"{system}\n\nReply with only a JSON object matching this schema:\n{json.dumps(schema.model_json_schema())}"
    with_schema = RunnableLambda(lambda _: [SystemMessage(spelled_out), HumanMessage(user)])
    for attempt in range(2):
        groq = [m.with_structured_output(schema, method="json_schema") for m in _groq_models()]
        nvidia = [with_schema | m | _parse(schema) for m in _nvidia_models()]
        try:
            result = _chain(groq + nvidia).invoke(messages)
            audit.record("model", TASKS.get(schema.__name__, schema.__name__),
                         instructions=system, sent=user, replied=result.model_dump())
            return result
        except LLMUnavailable:
            raise
        except Exception as error:
            log.warning("All models failed (attempt %s): %s", attempt + 1, type(error).__name__)
            audit.record("error", f"Model call failed: {TASKS.get(schema.__name__, schema.__name__)}",
                         attempt=attempt + 1, reason=type(error).__name__)
            if attempt:
                raise LLMUnavailable(f"All models failed: {type(error).__name__}") from error
            time.sleep(RETRY_WAIT_SECONDS)  # per-minute limits clear quickly


def with_tools(tools: list) -> Runnable:
    """Tool calling stays on Groq: the NVIDIA model returns invented tool calls."""
    return _chain([m.bind_tools(tools) for m in _groq_models()])
