from functools import lru_cache

from app.config import get_settings


@lru_cache
def tracing_callbacks() -> tuple:
    """Langfuse records every model call with its tokens, when keys are set."""
    settings = get_settings()
    if not (settings.langfuse_public_key and settings.langfuse_secret_key):
        return ()
    from langfuse import Langfuse
    from langfuse.langchain import CallbackHandler

    Langfuse(public_key=settings.langfuse_public_key, secret_key=settings.langfuse_secret_key,
             base_url=settings.langfuse_base_url)
    return (CallbackHandler(),)


def run_config(thread_id: str) -> dict:
    return {"configurable": {"thread_id": thread_id}, "callbacks": list(tracing_callbacks()),
            "max_concurrency": 3, "recursion_limit": 60}
