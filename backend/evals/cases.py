"""Evaluation cases: question + pandas-computed ground truth + comparison.

Each case knows how to (a) compute the expected answer from the dataframe that
backs the database, and (b) read the agent's executed results and compare. This
measures *real* accuracy — the agent must generate a pipeline, run it, and the
returned numbers must match an independent computation.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pandas as pd

from app.agent.service import AgentAnswer


@dataclass
class CaseResult:
    passed: bool
    expected: Any
    actual: Any
    detail: str = ""


@dataclass
class EvalCase:
    id: str
    question: str
    check: Callable[[AgentAnswer, pd.DataFrame], CaseResult]
    tag: str = "data"


def _first(results: list[dict]) -> dict:
    return results[0] if results else {}


def _approx(a: Any, b: Any, rel: float = 0.01, abs_tol: float = 0.5) -> bool:
    try:
        a, b = float(a), float(b)
    except (TypeError, ValueError):
        return False
    return abs(a - b) <= max(abs_tol, rel * abs(b))


# ----------------------------------------------------------------- checks ----


def _check_count_year(ans: AgentAnswer, df: pd.DataFrame) -> CaseResult:
    expected = int((df["creation_date"].dt.year == 2014).sum())
    actual = _first(ans.results).get("order_count")
    return CaseResult(actual == expected, expected, actual, "orders created in 2014")


def _check_count_quarter(ans: AgentAnswer, df: pd.DataFrame) -> CaseResult:
    mask = (df["creation_date"].dt.year == 2013) & (df["creation_date"].dt.quarter == 3)
    expected = int(mask.sum())
    actual = _first(ans.results).get("order_count")
    return CaseResult(actual == expected, expected, actual, "orders created in Q3 2013")


def _check_top_item(ans: AgentAnswer, df: pd.DataFrame) -> CaseResult:
    counts = df.groupby("item_name").size()
    expected_max = int(counts.max())
    top = _first(ans.results)
    name, count = top.get("_id"), top.get("order_count")
    passed = count == expected_max and int(counts.get(name, -1)) == expected_max
    return CaseResult(passed, f"max_count={expected_max}", f"{name}={count}", "most frequent item")


def _check_total_spend(ans: AgentAnswer, df: pd.DataFrame) -> CaseResult:
    expected = round(float(df["total_price"].sum()), 2)
    actual = _first(ans.results).get("total_spend")
    return CaseResult(_approx(actual, expected), expected, actual, "total spend")


def _check_top_quarter(ans: AgentAnswer, df: pd.DataFrame) -> CaseResult:
    g = (
        df.assign(y=df["creation_date"].dt.year, q=df["creation_date"].dt.quarter)
        .groupby(["y", "q"])["total_price"]
        .sum()
    )
    ey, eq = g.idxmax()
    _id = _first(ans.results).get("_id", {}) or {}
    actual = (_id.get("year"), _id.get("quarter"))
    passed = actual[0] == ey and actual[1] == eq
    return CaseResult(passed, (int(ey), int(eq)), actual, "quarter with highest spend")


def _check_smalltalk(ans: AgentAnswer, _df: pd.DataFrame) -> CaseResult:
    return CaseResult(ans.category == "smalltalk", "smalltalk", ans.category, "routing")


CASES: list[EvalCase] = [
    EvalCase("count_orders_year", "How many orders were created in 2014?", _check_count_year),
    EvalCase("count_orders_quarter", "How many orders were created in Q3 2013?", _check_count_quarter),
    EvalCase("most_frequent_items", "What are the most frequently ordered line items?", _check_top_item),
    EvalCase("total_spend", "What was the total spending?", _check_total_spend),
    EvalCase("top_quarter_spend", "Which quarter had the highest spending?", _check_top_quarter),
    EvalCase("smalltalk_routing", "hi there", _check_smalltalk, tag="routing"),
]
