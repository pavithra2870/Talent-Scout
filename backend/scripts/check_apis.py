"""Makes one small call to each external service. Run from backend/: python -m scripts.check_apis"""

import httpx
from langchain_core.tools import tool
from langchain_groq import ChatGroq
from langchain_nvidia_ai_endpoints import ChatNVIDIA
from pydantic import BaseModel

from app.config import get_settings, split_keys

settings = get_settings()


def secrets() -> list[str]:
    raw = [v for k, v in settings.model_dump().items() if k.endswith(("_keys", "_key"))]
    return [key for value in raw for key in split_keys(value)]


def redact(text: str) -> str:
    for key in secrets():
        text = text.replace(key, "***")
    return text


def adzuna():
    app_id, app_key = settings.adzuna_credentials
    response = httpx.get(
        "https://api.adzuna.com/v1/api/jobs/in/search/1",
        params={"app_id": app_id, "app_key": app_key, "what": "data analyst",
                "where": "Bangalore", "results_per_page": 50},
        timeout=30,
    )
    response.raise_for_status()
    body = response.json()
    jobs = body["results"]
    lengths = [len(j.get("description", "")) for j in jobs]
    print(f"  total={body.get('count')} returned={len(jobs)}")
    print(f"  description chars: min={min(lengths)} max={max(lengths)}")
    print(f"  with salary={sum('salary_min' in j for j in jobs)} "
          f"predicted={sum(str(j.get('salary_is_predicted')) == '1' for j in jobs)}")
    print(f"  fields: {sorted(jobs[0])}")


def jooble():
    key = split_keys(settings.jooble_api_keys)[0]
    response = httpx.post(f"https://jooble.org/api/{key}",
                          json={"keywords": "data analyst", "location": "Bangalore"}, timeout=30)
    response.raise_for_status()
    body = response.json()
    jobs = body.get("jobs", [])
    print(f"  total={body.get('totalCount')} returned={len(jobs)}")
    if jobs:
        print(f"  snippet chars: max={max(len(j.get('snippet', '')) for j in jobs)}")
        print(f"  fields: {sorted(jobs[0])}")


@tool
def search_postings(title: str, location: str) -> str:
    """Search job postings for a title in a location."""
    return ""


def groq():
    for number, key in enumerate(split_keys(settings.groq_api_keys), 1):
        response = httpx.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={"model": settings.groq_model, "messages": [{"role": "user", "content": "Say ok"}],
                  "max_tokens": 50},
            timeout=30,
        )
        limits = {k.removeprefix("x-ratelimit-limit-"): v for k, v in response.headers.items()
                  if k.startswith("x-ratelimit-limit-")}
        print(f"  key {number}: status={response.status_code} limits={limits}")
    model = ChatGroq(model=settings.groq_model, api_key=split_keys(settings.groq_api_keys)[0])
    calls = model.bind_tools([search_postings]).invoke("Find data analyst jobs in Bangalore").tool_calls
    print(f"  tool call: {[(c['name'], c['args']) for c in calls]}")


class Skills(BaseModel):
    skills: list[str]


def nvidia():
    model = ChatNVIDIA(model=settings.nvidia_model, api_key=split_keys(settings.nvidia_api_keys)[0],
                       max_completion_tokens=1024)
    text = "We need a data analyst with SQL, Excel, Power BI and Python."
    print(f"  structured output: {model.with_structured_output(Skills).invoke(text)}")
    calls = model.bind_tools([search_postings]).invoke("Find data analyst jobs in Bangalore").tool_calls
    print(f"  tool call: {[(c['name'], c['args']) for c in calls]}")


def langfuse():
    from langfuse import Langfuse

    client = Langfuse(public_key=settings.langfuse_public_key, secret_key=settings.langfuse_secret_key,
                      base_url=settings.langfuse_base_url)
    print(f"  auth ok: {client.auth_check()}")


if __name__ == "__main__":
    for check in (adzuna, jooble, groq, nvidia, langfuse):
        print(f"\n{check.__name__}")
        try:
            check()
        except Exception as error:  # report every service, even if one fails
            print(f"  FAILED {type(error).__name__}: {redact(str(error))[:400]}")
