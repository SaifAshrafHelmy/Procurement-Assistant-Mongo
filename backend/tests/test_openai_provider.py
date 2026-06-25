"""Tests for the OpenAI provider using an injected fake client.

IMPORTANT: these tests make **no network calls** and cost **nothing**. The
OpenAI SDK is replaced by a fake that records the request and returns a canned
response, so we can verify request shaping and usage/response parsing offline.
"""

from __future__ import annotations

from types import SimpleNamespace

from app.agent.prompts import PLANNER_SCHEMA, ROUTER_SCHEMA
from app.llm.base import LLMMessage, ModelTier
from app.llm.providers.openai_client import OpenAILLMClient


class _FakeCompletions:
    def __init__(self, content: str):
        self._content = content
        self.captured: dict = {}

    def create(self, **kwargs):
        self.captured = kwargs
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=self._content))],
            usage=SimpleNamespace(
                prompt_tokens=42,
                completion_tokens=7,
                prompt_tokens_details=SimpleNamespace(cached_tokens=10),
            ),
        )


class _FakeClient:
    def __init__(self, content: str):
        self.chat = SimpleNamespace(completions=_FakeCompletions(content))


def _make(content: str) -> OpenAILLMClient:
    return OpenAILLMClient(api_key="sk-test", client=_FakeClient(content))


def test_defaults_to_cheapest_model():
    client = _make("{}")
    assert client.model_for_tier(ModelTier.FAST) == "gpt-4o-mini"
    assert client.model_for_tier(ModelTier.SMART) == "gpt-4o-mini"


def test_complete_json_parses_and_uses_json_mode():
    client = _make('{"category": "data_query"}')
    data, result = client.complete_json(
        system="Return JSON.",
        messages=[LLMMessage("user", "total spend?")],
        tier=ModelTier.FAST,
        json_schema=ROUTER_SCHEMA,
    )
    assert data == {"category": "data_query"}
    # JSON mode requested (guarantees valid JSON on cheap models).
    assert client._client.chat.completions.captured["response_format"] == {"type": "json_object"}
    # Usage parsed, including cached tokens.
    assert result.usage.input_tokens == 42
    assert result.usage.output_tokens == 7
    assert result.usage.cached_input_tokens == 10


def test_complete_json_handles_bad_json():
    client = _make("not json at all")
    data, _ = client.complete_json(
        system="x",
        messages=[LLMMessage("user", "q")],
        tier=ModelTier.SMART,
        json_schema=PLANNER_SCHEMA,
    )
    assert data == {}


def test_complete_returns_text():
    client = _make("Here is your answer.")
    result = client.complete(
        system="x", messages=[LLMMessage("user", "q")], tier=ModelTier.SMART
    )
    assert result.text == "Here is your answer."
    assert result.model == "gpt-4o-mini"


def test_real_client_has_bounded_timeout_and_retries():
    # Constructs the real SDK client (no network call) to verify hang/cost guards.
    client = OpenAILLMClient(api_key="sk-test")
    assert client._client.max_retries == 1
    # timeout is set to 30s (not the SDK's long default).
    assert client._client.timeout == 30.0
