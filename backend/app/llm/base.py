"""Provider-agnostic LLM interface (Strategy pattern).

Every agent node depends only on ``LLMClient`` — never on a vendor SDK. This
keeps the LLM choice deferred: implement a subclass per provider and select it
via configuration. Two *tiers* let us route cheap work (routing/classification)
to a small model and reserve a capable model for query planning + synthesis,
which is the main cost lever.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from app.core.cost import TokenUsage


class ModelTier(StrEnum):
    FAST = "fast"   # cheap model: routing, classification
    SMART = "smart"  # capable model: query generation, answer synthesis


@dataclass
class LLMMessage:
    role: str  # "user" | "assistant"
    content: str


@dataclass
class LLMResult:
    text: str
    usage: TokenUsage
    model: str
    raw: Any = None


class LLMClient(ABC):
    """Abstract base every provider implements.

    Subclasses resolve a concrete model id per tier (config override or the
    provider's built-in default) and report token usage so cost can be tracked.
    """

    def __init__(self, *, fast_model: str, smart_model: str) -> None:
        self._models: dict[ModelTier, str] = {
            ModelTier.FAST: fast_model,
            ModelTier.SMART: smart_model,
        }

    def model_for_tier(self, tier: ModelTier) -> str:
        return self._models[tier]

    @abstractmethod
    def complete(
        self,
        *,
        system: str,
        messages: list[LLMMessage],
        tier: ModelTier,
        max_tokens: int = 1024,
        temperature: float = 0.0,
    ) -> LLMResult:
        """Return free-form text."""

    @abstractmethod
    def complete_json(
        self,
        *,
        system: str,
        messages: list[LLMMessage],
        tier: ModelTier,
        json_schema: dict | None = None,
        max_tokens: int = 1024,
        temperature: float = 0.0,
    ) -> tuple[dict, LLMResult]:
        """Return a parsed JSON object plus the raw result.

        Implementations should use the provider's native structured-output /
        tool-calling mode where available so the response is valid JSON without
        extra retries (a cost saving).
        """
