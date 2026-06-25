"""Synthesizer answer-coercion tests (no DB / no network).

Guards against the Q10 failure where the model returned a nested object and the
raw JSON leaked into the user-facing answer.
"""

from __future__ import annotations

from app.agent.context import AgentContext
from app.agent.nodes import route_after_validator, synthesizer_node
from app.core.cost import TokenUsage
from app.llm.base import LLMResult, ModelTier


class _FakeLLM:
    def __init__(self, data):
        self._data = data

    def model_for_tier(self, _tier=ModelTier.SMART):
        return "fake"

    def complete(self, **_kwargs):
        return LLMResult(text="x", usage=TokenUsage(), model="fake")

    def complete_json(self, **_kwargs):
        return self._data, LLMResult(text="{}", usage=TokenUsage(), model="fake")


def _ctx(llm) -> AgentContext:
    # synthesizer_node only touches ctx.llm.
    return AgentContext(llm=llm, collection=None, schema_card=None, settings=None)


def _state():
    return {"question": "q", "raw_results": [{"x": 1}], "cost_entries": []}


def test_plain_string_answer():
    out = synthesizer_node(_state(), _ctx(_FakeLLM({"answer": "Direct", "followups": ["a"]})))
    assert out["answer"] == "Direct"
    assert out["followups"] == ["a"]


def test_unwraps_double_nested_answer():
    llm = _FakeLLM({"answer": {"answer": "Hello", "followups": []}})
    out = synthesizer_node(_state(), _ctx(llm))
    assert out["answer"] == "Hello"


def test_unformattable_answer_falls_back_without_leaking_json():
    out = synthesizer_node(_state(), _ctx(_FakeLLM({"answer": [1, 2, 3]})))
    assert "{" not in out["answer"]  # no raw JSON leaked
    assert "query panel" in out["answer"].lower()


def test_unsupported_operation_refuses_gracefully():
    # When the planner returns operation="unsupported", the agent declines (no LLM call,
    # no fabricated field) and routes straight to the synthesizer.
    state = {"operation": "unsupported", "rationale": "no supplier performance ratings exist"}
    out = synthesizer_node(state, _ctx(_FakeLLM({})))
    assert "can't answer" in out["answer"].lower()
    assert "performance ratings" in out["answer"].lower()
    assert out["result_count"] == 0
    assert route_after_validator(state, max_retries=2) == "synthesizer"
