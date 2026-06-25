"""Application configuration via environment variables.

All settings have safe defaults so the app boots with **zero configuration**
(mock LLM provider + local MongoDB). Only override what you need in `.env`.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

ProviderName = Literal["mock", "anthropic", "openai", "gemini"]

# The repo root holds the canonical .env. Resolve it absolutely so the backend
# finds it whether launched from the repo root or from backend/.
_REPO_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        # Later files take precedence: a backend/.env (cwd) overrides the root one.
        env_file=(str(_REPO_ROOT / ".env"), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ---- MongoDB ----
    mongo_uri: str = "mongodb://localhost:27017"
    mongo_db: str = "procurement"
    mongo_collection: str = "purchases"

    # ---- LLM provider ----
    llm_provider: ProviderName = "mock"
    # Per-tier model overrides. Empty -> the provider's built-in default.
    llm_model_fast: str = ""
    llm_model_smart: str = ""

    anthropic_api_key: str = ""
    openai_api_key: str = ""
    google_api_key: str = ""

    # ---- Agent behavior ----
    agent_max_retries: int = 2
    query_result_limit: int = 1000
    query_timeout_ms: int = 15000

    # ---- App ----
    log_level: str = "INFO"
    cors_origins: str = "http://localhost:5173"

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    """Cached settings singleton."""
    return Settings()
