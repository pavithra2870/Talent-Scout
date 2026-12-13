"""All settings come from environment variables (or the .env file at the project root)."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[2]


def split_keys(value: str) -> list[str]:
    """Key variables may hold several comma-separated values."""
    return [part.strip() for part in value.split(",") if part.strip()]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=ROOT / ".env", extra="ignore")

    groq_api_keys: str = ""
    nvidia_api_keys: str = ""
    adzuna_app_keys: str = ""  # Adzuna application IDs
    adzuna_api_keys: str = ""  # Adzuna application keys, in the same order as the IDs
    jooble_api_keys: str = ""
    tavily_api_keys: str = ""

    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_base_url: str = ""

    groq_model: str = "openai/gpt-oss-20b"
    nvidia_model: str = "nvidia/nemotron-3.5-lightning-30b-a3b"
    web_research: bool = True  # Tavily: full ad text and intern stipend reports
    database_url: str = ""  # Postgres address; empty means local SQLite
    allowed_origins: str = "http://localhost:5173"  # comma-separated frontend addresses

    @property
    def adzuna_credentials(self) -> tuple[str, str]:
        """Only the first pair is used: Adzuna's terms forbid multiple accounts."""
        ids, keys = split_keys(self.adzuna_app_keys), split_keys(self.adzuna_api_keys)
        if not ids or not keys:
            raise RuntimeError("Set ADZUNA_APP_KEYS (application ID) and ADZUNA_API_KEYS (application key)")
        return ids[0], keys[0]


@lru_cache
def get_settings() -> Settings:
    return Settings()
