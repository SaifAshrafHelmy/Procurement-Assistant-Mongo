"""OpenAI provider.

Uses the Chat Completions API with **JSON mode** for structured output. JSON
mode is supported on the cheap models and avoids the strict-schema constraints
that would reject our free-form ``pipeline`` array, while still guaranteeing
valid JSON (the prompts already specify the exact shape).

Cost notes:
- Defaults to the cheapest reliable model (``gpt-4o-mini``) for **both** tiers.
  Override ``LLM_MODEL_FAST`` / ``LLM_MODEL_SMART`` for an even cheaper nano model.
- ``temperature=0`` and tight ``max_tokens`` keep output small.
- OpenAI automatically caches long static prompt prefixes, which benefits the
  schema-card system prompt; cached input tokens are reported back for accounting.

NOTE: ``max_tokens``/``temperature`` suit ``gpt-4o-mini``. Some newer reasoning
models require ``max_completion_tokens`` and reject ``temperature`` — adjust here
if you switch to one of those.
"""

from __future__ import annotations

import json

from app.core.cost import TokenUsage
from app.llm.base import LLMClient, LLMMessage, LLMResult, ModelTier

# Cheapest reliable default; override per tier via env.
_DEFAULT_FAST = "gpt-4o-mini"
_DEFAULT_SMART = "gpt-4o-mini"


class OpenAILLMClient(LLMClient):
    def __init__(
        self,
        *,
        api_key: str,
        fast_model: str = "",
        smart_model: str = "",
        client=None,  # injectable for testing (no network)
    ) -> None:
        super().__init__(
            fast_model=fast_model or _DEFAULT_FAST,
            smart_model=smart_model or _DEFAULT_SMART,
        )
        if client is not None:
            self._client = client
            return
        if not api_key:
            raise ValueError("OPENAI_API_KEY is required for the openai provider.")
        try:
            from openai import OpenAI  # noqa: PLC0415  (lazy: optional dependency)
        except ImportError as exc:  # pragma: no cover - depends on optional dep
            raise RuntimeError(
                "The 'openai' package is not installed. Run: pip install openai"
            ) from exc
        # Bound every request so a stuck network can't hang the agent or
        # silently multiply cost: 30s per attempt, at most 1 retry.
        self._client = OpenAI(api_key=api_key, timeout=30.0, max_retries=1)

    @staticmethod
    def _to_messages(system: str, messages: list[LLMMessage]) -> list[dict]:
        return [
            {"role": "system", "content": system},
            *[{"role": m.role, "content": m.content} for m in messages],
        ]

    @staticmethod
    def _usage(resp) -> TokenUsage:
        u = getattr(resp, "usage", None)
        if u is None:
            return TokenUsage()
        cached = 0
        details = getattr(u, "prompt_tokens_details", None)
        if details is not None:
            cached = getattr(details, "cached_tokens", 0) or 0
        return TokenUsage(
            input_tokens=getattr(u, "prompt_tokens", 0) or 0,
            output_tokens=getattr(u, "completion_tokens", 0) or 0,
            cached_input_tokens=cached,
        )

    def complete(
        self,
        *,
        system: str,
        messages: list[LLMMessage],
        tier: ModelTier,
        max_tokens: int = 1024*8,
        temperature: float = 0.0,
    ) -> LLMResult:
        model = self.model_for_tier(tier)
        resp = self._client.chat.completions.create(
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            messages=self._to_messages(system, messages),
        )
        text = resp.choices[0].message.content or ""
        return LLMResult(text=text, usage=self._usage(resp), model=model, raw=resp)

    def complete_json(
        self,
        *,
        system: str,
        messages: list[LLMMessage],
        tier: ModelTier,
        json_schema: dict | None = None,
        max_tokens: int = 1024 * 8,
        temperature: float = 0.0,
    ) -> tuple[dict, LLMResult]:
        model = self.model_for_tier(tier)
        resp = self._client.chat.completions.create(
            model=model,
            temperature=temperature,
            max_tokens=max_tokens,
            messages=self._to_messages(system, messages),
            response_format={"type": "json_object"},
        )
        content = resp.choices[0].message.content or "{}"
        try:
            data = json.loads(content)
        except json.JSONDecodeError:
            data = {}
        return data, LLMResult(text=content, usage=self._usage(resp), model=model, raw=resp)
