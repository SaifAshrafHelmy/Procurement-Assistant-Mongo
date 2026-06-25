"""Anthropic (Claude) provider — reference implementation.

PLACEHOLDER STATUS: this is a complete, idiomatic implementation but it is
*untested* until an API key is supplied and ``anthropic`` is installed. It is
provided so that "choose Claude later" is a one-line config change.

Cost levers baked in:
- **Prompt caching** on the (large, static) system prompt via ``cache_control``,
  so the schema card is billed at the cheap cached rate on repeat calls.
- **Tier-based model selection**: a small model (Haiku) for routing and a
  capable model (Sonnet) for planning/synthesis.
- **Forced tool use** for structured output, avoiding JSON-parse retries.

To finish: ``pip install anthropic``, set ``ANTHROPIC_API_KEY`` and
``LLM_PROVIDER=anthropic`` (optionally override ``LLM_MODEL_FAST/SMART``), and
verify against the current SDK version.
"""

from __future__ import annotations

import json

from app.core.cost import TokenUsage
from app.llm.base import LLMClient, LLMMessage, LLMResult, ModelTier

# Sensible, cost-aware defaults (override via env if desired).
_DEFAULT_FAST = "claude-haiku-4-5-20251001"
_DEFAULT_SMART = "claude-sonnet-4-6"


class AnthropicLLMClient(LLMClient):
    def __init__(self, *, api_key: str, fast_model: str = "", smart_model: str = "") -> None:
        super().__init__(
            fast_model=fast_model or _DEFAULT_FAST,
            smart_model=smart_model or _DEFAULT_SMART,
        )
        if not api_key:
            raise ValueError("ANTHROPIC_API_KEY is required for the anthropic provider.")
        try:
            import anthropic  # noqa: PLC0415  (lazy import keeps it optional)
        except ImportError as exc:  # pragma: no cover - depends on optional dep
            raise RuntimeError(
                "The 'anthropic' package is not installed. Run: pip install anthropic"
            ) from exc
        self._client = anthropic.Anthropic(api_key=api_key)

    def _cached_system(self, system: str) -> list[dict]:
        # Mark the static system prompt as cacheable to cut input-token cost.
        return [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]

    @staticmethod
    def _to_anthropic_messages(messages: list[LLMMessage]) -> list[dict]:
        return [{"role": m.role, "content": m.content} for m in messages]

    @staticmethod
    def _usage(resp) -> TokenUsage:
        u = getattr(resp, "usage", None)
        if u is None:
            return TokenUsage()
        return TokenUsage(
            input_tokens=getattr(u, "input_tokens", 0) or 0,
            output_tokens=getattr(u, "output_tokens", 0) or 0,
            cached_input_tokens=getattr(u, "cache_read_input_tokens", 0) or 0,
        )

    def complete(
        self,
        *,
        system: str,
        messages: list[LLMMessage],
        tier: ModelTier,
        max_tokens: int = 1024,
        temperature: float = 0.0,
    ) -> LLMResult:
        model = self.model_for_tier(tier)
        resp = self._client.messages.create(
            model=model,
            max_tokens=max_tokens,
            temperature=temperature,
            system=self._cached_system(system),
            messages=self._to_anthropic_messages(messages),
        )
        text = "".join(block.text for block in resp.content if block.type == "text")
        return LLMResult(text=text, usage=self._usage(resp), model=model, raw=resp)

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
        model = self.model_for_tier(tier)
        tool = {
            "name": "emit",
            "description": "Return the structured result.",
            "input_schema": json_schema or {"type": "object"},
        }
        resp = self._client.messages.create(
            model=model,
            max_tokens=max_tokens,
            temperature=temperature,
            system=self._cached_system(system),
            messages=self._to_anthropic_messages(messages),
            tools=[tool],
            tool_choice={"type": "tool", "name": "emit"},
        )
        data: dict = {}
        for block in resp.content:
            if getattr(block, "type", None) == "tool_use":
                data = block.input  # already a parsed dict
                break
        else:
            # Fallback: try to parse text as JSON.
            text = "".join(b.text for b in resp.content if getattr(b, "type", None) == "text")
            data = json.loads(text) if text.strip() else {}
        return data, LLMResult(text=json.dumps(data), usage=self._usage(resp), model=model, raw=resp)
