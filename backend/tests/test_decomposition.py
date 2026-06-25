"""Tests for query decomposition (multi-part prompts). No network.

The heuristic gate is tested directly; the full multi-step orchestration is tested
end-to-end with a fake LLM and an in-memory Mongo (mongomock).
"""

from __future__ import annotations

import mongomock

from app.agent.context import AgentContext
from app.agent.nodes import _looks_multipart
from app.agent.service import ProcurementAgent
from app.config import Settings
from app.core.cost import TokenUsage
from app.db.schema_introspector import build_schema_card
from app.llm.base import LLMResult


def test_looks_multipart_single_questions():
    assert not _looks_multipart("Which department spent the most in 2014?")
    assert not _looks_multipart("What is the total spending?")
    # "between X and Y" is a range, not two requests.
    assert not _looks_multipart("How many days pass between creation and purchase date?")


def test_looks_multipart_multi_questions():
    assert _looks_multipart("Total spend in 2014 and how many distinct suppliers?")
    assert _looks_multipart("Which quarter was highest; who were the top suppliers?")
    assert _looks_multipart("Show the top supplier, then their spend by year.")


class _FakeLLM:
    """Returns canned structured output based on the requested JSON schema."""

    def model_for_tier(self, _tier=None):
        return "fake"

    def complete(self, **_k):
        return LLMResult(text="x", usage=TokenUsage(), model="fake")

    def complete_json(self, *, json_schema=None, **_k):
        props = set((json_schema or {}).get("properties", {}).keys())
        if "category" in props:
            data = {"category": "data_query"}
        elif "steps" in props:
            data = {"steps": [
                {"id": "s1", "question": "how many orders", "depends_on": []},
                {"id": "s2", "question": "how many again", "depends_on": ["s1"]},
            ]}
        elif "answer" in props:
            data = {"answer": "Combined answer covering both parts.", "followups": []}
        else:  # planner
            data = {"operation": "aggregate",
                    "pipeline": [{"$group": {"_id": None, "n": {"$sum": 1}}}],
                    "rationale": "count"}
        return data, LLMResult(text="", usage=TokenUsage(), model="fake")


def _agent() -> ProcurementAgent:
    client = mongomock.MongoClient()
    coll = client["t"]["purchases"]
    coll.insert_many([{"x": 1}, {"x": 2}, {"x": 3}])
    ctx = AgentContext(
        llm=_FakeLLM(),
        collection=coll,
        schema_card=build_schema_card(coll),
        settings=Settings(llm_provider="mock"),
    )
    return ProcurementAgent(ctx)


def test_multi_step_runs_each_subquestion_and_combines():
    # A multi-part prompt ("... and ...") routes through decompose -> multi_step.
    res = _agent().answer("how many orders and how many again?")
    assert res.answer == "Combined answer covering both parts."
    # The per-step plan is surfaced for transparency (one entry per sub-question).
    assert res.pipeline is not None and len(res.pipeline) == 2
    assert {p["step"] for p in res.pipeline} == {"s1", "s2"}
    assert res.result_count == 2  # one count row per step
