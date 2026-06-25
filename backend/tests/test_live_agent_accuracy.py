"""Live accuracy test: real agent vs. ground truth computed from MongoDB.

Ground truth below was computed by querying the real dataset directly with the
Mongo shell (not via the agent), so this checks whether the LLM-driven agent
generates pipelines that reproduce the correct answers.

╔══════════════════════════════════════════════════════════════════════════╗
║  COST: the live test calls the CONFIGURED LLM provider. With openai it     ║
║  SPENDS MONEY (a few cents total on gpt-4o-mini). It is SKIPPED by default. ║
║  Run it explicitly:                                                        ║
║      RUN_LIVE_AGENT=1 pytest tests/test_live_agent_accuracy.py -v          ║
║  (PowerShell:  $env:RUN_LIVE_AGENT=1; pytest tests/test_live_agent_accuracy.py -v) ║
╚══════════════════════════════════════════════════════════════════════════╝

The matcher unit tests at the bottom always run and cost nothing.
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

from evals.matchers import name_matches, number_matches

RUN_LIVE = os.getenv("RUN_LIVE_AGENT") == "1"
live = pytest.mark.skipif(
    not RUN_LIVE,
    reason="Live agent test calls the configured LLM (spends money). Set RUN_LIVE_AGENT=1.",
)


# ----------------------------------------------------------- ground truth ----
# Values computed directly from MongoDB on the real dataset (2012–2015 extract).

CASES = [
    {
        "id": "orders_fy_2013_2014",
        "question": "How many purchase orders were created in fiscal year 2013-2014?",
        "expected": 120636,
        "check": lambda a: number_matches(120636, a),
    },
    {
        "id": "top_department_by_spend",
        "question": "Which department had the highest total spending?",
        "expected": "Health Care Services, Department of",
        "check": lambda a: name_matches("Health Care Services", a),
    },
    {
        "id": "most_frequent_item",
        "question": "What is the most frequently ordered line item?",
        "expected": "Medical Supplies",
        "check": lambda a: name_matches("Medical Supplies", a),
    },
    {
        "id": "total_spend_all",
        "question": "What is the total spending across all purchase orders?",
        "expected": 151243580498,
        "check": lambda a: number_matches(151243580498, a),
    },
    {
        "id": "orders_q2_2014",
        "question": "How many orders were created in the second quarter of 2014?",
        "expected": 40549,
        "check": lambda a: number_matches(40549, a),
    },
    {
        "id": "top_supplier_by_orders",
        "question": "Which supplier received the most orders?",
        "expected": "Voyager Fleet Systems Inc",
        "check": lambda a: name_matches("Voyager Fleet Systems", a),
    },
    {
        "id": "corrections_total_spend",
        "question": "How much did the Department of Corrections and Rehabilitation spend in total?",
        "expected": 4711857451,
        "check": lambda a: number_matches(4711857451, a),
    },
]


# --------------------------------------------------------------- live test ---


@pytest.fixture(scope="module")
def live_agent():
    from app.agent.context import AgentContext
    from app.agent.service import ProcurementAgent
    from app.config import get_settings
    from app.db.mongo import create_client, get_collection
    from app.db.schema_introspector import build_schema_card
    from app.llm.factory import build_llm_client

    settings = get_settings()
    client = create_client(settings)
    collection = get_collection(client, settings)
    if collection.estimated_document_count() == 0:
        client.close()
        pytest.skip("Collection is empty — load the dataset first (load_csv / seed_demo).")

    ctx = AgentContext(
        llm=build_llm_client(settings),
        collection=collection,
        schema_card=build_schema_card(collection),
        settings=settings,
    )
    yield ProcurementAgent(ctx)
    client.close()


@live
@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_live_agent_matches_ground_truth(live_agent, case):
    ans = live_agent.answer(case["question"])
    assert case["check"](ans), (
        f"\nQ: {case['question']}"
        f"\nexpected ~ {case['expected']!r}"
        f"\nanswer  : {ans.answer}"
        f"\npipeline: {ans.pipeline}"
        f"\nresults : {ans.results[:5]}"
    )


# ------------------------------------------------ matcher unit tests (free) --


def _fake(answer="", results=None):
    return SimpleNamespace(answer=answer, results=results or [])


def test_number_matcher_via_results():
    assert number_matches(120636, _fake(results=[{"order_count": 120636}]))


def test_number_matcher_via_answer_text():
    assert number_matches(40549, _fake(answer="There were 40,549 orders in Q2 2014."))


def test_number_matcher_rejects_wrong_value():
    assert not number_matches(120636, _fake(answer="nope", results=[{"x": 5}]))


def test_name_matcher_via_answer():
    assert name_matches("Health Care Services", _fake(answer="Top: Health Care Services, Dept of."))


def test_name_matcher_via_results():
    assert name_matches("Voyager Fleet Systems", _fake(results=[{"_id": "Voyager Fleet Systems Inc"}]))


def test_name_matcher_rejects_wrong():
    assert not name_matches("Medical Supplies", _fake(answer="something else", results=[{"_id": "PEN"}]))
