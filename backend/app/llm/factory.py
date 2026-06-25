"""LLM provider factory (Factory pattern).

Resolves the configured ``LLM_PROVIDER`` into a concrete ``LLMClient``. Provider
modules are imported lazily so their optional SDK dependencies are only required
when that provider is actually selected.
"""

from __future__ import annotations

from app.config import Settings, get_settings
from app.core.logging import get_logger
from app.llm.base import LLMClient

logger = get_logger(__name__)


def build_llm_client(settings: Settings | None = None) -> LLMClient:
    settings = settings or get_settings()
    provider = settings.llm_provider.lower()
    logger.info("Initializing LLM provider: %s", provider)

    if provider == "mock":
        from app.llm.providers.mock import MockLLMClient

        return MockLLMClient()

    if provider == "anthropic":
        from app.llm.providers.anthropic_client import AnthropicLLMClient

        return AnthropicLLMClient(
            api_key=settings.anthropic_api_key,
            fast_model=settings.llm_model_fast,
            smart_model=settings.llm_model_smart,
        )

    if provider == "openai":
        from app.llm.providers.openai_client import OpenAILLMClient

        return OpenAILLMClient(
            api_key=settings.openai_api_key,
            fast_model=settings.llm_model_fast,
            smart_model=settings.llm_model_smart,
        )

    if provider == "gemini":
        from app.llm.providers.gemini_client import GeminiLLMClient

        return GeminiLLMClient(
            api_key=settings.google_api_key,
            fast_model=settings.llm_model_fast,
            smart_model=settings.llm_model_smart,
        )

    raise ValueError(f"Unknown LLM_PROVIDER: {settings.llm_provider!r}")
