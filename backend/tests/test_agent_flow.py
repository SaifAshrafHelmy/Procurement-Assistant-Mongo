"""End-to-end agent test on an in-memory Mongo (mongomock) + mock LLM.

Exercises the full graph: router -> planner -> validator -> executor ->
synthesizer, with a real (in-memory) aggregation actually executed.
"""

from __future__ import annotations

from datetime import datetime

import mongomock
import pytest

from app.agent.context import AgentContext
from app.agent.service import ProcurementAgent
from app.config import Settings
from app.db.schema_introspector import build_schema_card
from app.llm.providers.mock import MockLLMClient


@pytest.fixture
def agent() -> ProcurementAgent:
    client = mongomock.MongoClient()
    coll = client["procurement"]["purchases"]
    coll.insert_many(
        [
            {"item_name": "PEN", "total_price": 10.0, "quantity": 2,
             "creation_date": datetime(2014, 4, 1)},
            {"item_name": "PEN", "total_price": 5.0, "quantity": 1,
             "creation_date": datetime(2014, 5, 1)},
            {"item_name": "DESK", "total_price": 100.0, "quantity": 1,
             "creation_date": datetime(2013, 1, 1)},
        ]
    )
    settings = Settings(llm_provider="mock")
    card = build_schema_card(coll)
    ctx = AgentContext(
        llm=MockLLMClient(), collection=coll, schema_card=card, settings=settings
    )
    return ProcurementAgent(ctx)


def test_top_items_end_to_end(agent: ProcurementAgent):
    res = agent.answer("What are the most frequently ordered line items?")
    assert res.category == "data_query"
    assert res.operation == "aggregate"
    assert res.pipeline
    assert res.result_count >= 1
    # PEN appears twice -> should rank first.
    top = res.results[0]
    assert top["_id"] == "PEN"
    assert top["order_count"] == 2


def test_smalltalk_short_circuits(agent: ProcurementAgent):
    res = agent.answer("hello there")
    assert res.category == "smalltalk"
    assert res.result_count == 0
    assert not res.pipeline  # planner never ran


def test_help_lists_capabilities(agent: ProcurementAgent):
    res = agent.answer("what can you do?")
    assert res.category == "help"
    assert "orders" in res.answer.lower()


def test_agent_survives_graph_failure(agent: ProcurementAgent):
    # A crash anywhere in the graph must not hang or 500 — it degrades gracefully.
    class _Boom:
        def invoke(self, *_a, **_k):
            raise RuntimeError("boom")

    agent.graph = _Boom()
    res = agent.answer("anything")
    assert "couldn't complete" in res.answer.lower()
    assert res.results == []
    assert any("agent_error" in w for w in res.warnings)
