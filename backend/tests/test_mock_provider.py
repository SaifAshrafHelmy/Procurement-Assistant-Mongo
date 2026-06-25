"""Unit tests for the heuristic mock provider (no DB / no network)."""

from __future__ import annotations

from app.agent.prompts import PLANNER_SCHEMA, ROUTER_SCHEMA
from app.llm.base import LLMMessage, ModelTier
from app.llm.providers.mock import MockLLMClient


def _ask_plan(question: str):
    client = MockLLMClient()
    data, _ = client.complete_json(
        system="",
        messages=[LLMMessage("user", question)],
        tier=ModelTier.SMART,
        json_schema=PLANNER_SCHEMA,
    )
    return data


def _classify(question: str) -> str:
    client = MockLLMClient()
    data, _ = client.complete_json(
        system="",
        messages=[LLMMessage("user", question)],
        tier=ModelTier.FAST,
        json_schema=ROUTER_SCHEMA,
    )
    return data["category"]


def test_count_orders_with_period():
    data = _ask_plan("How many orders were created in Q2 2014?")
    assert data["operation"] == "aggregate"
    stages = data["pipeline"]
    assert any("$count" in s for s in stages)
    assert any("$match" in s for s in stages)


def test_top_items_plan():
    data = _ask_plan("What are the most frequently ordered line items?")
    stages = data["pipeline"]
    assert any("$group" in s for s in stages)
    assert any("$sort" in s for s in stages)


def test_quarter_highest_spend_plan():
    data = _ask_plan("Which quarter had the highest spending?")
    stages = data["pipeline"]
    assert any("$group" in s for s in stages)


def test_router_classification():
    assert _classify("hello there") == "smalltalk"
    assert _classify("what can you do?") == "help"
    assert _classify("total spend by department") == "data_query"


def test_router_word_boundaries():
    # "hi" must not match inside "which"/"highest" (regression).
    assert _classify("Which quarter had the highest spending?") == "data_query"
    assert _classify("Which supplier had the highest total?") == "data_query"
