"""Deterministic, zero-cost mock LLM provider.

This is **not** a real model — it is a heuristic stand-in so the whole system
(API + agent graph + DB) runs, is testable, and is demoable **without any API
key or token cost**. It recognizes the dataset's headline question shapes and
emits real MongoDB aggregation pipelines for them; anything else falls back to a
safe preview query.

Swapping in a real provider is purely additive: implement the same interface in
a sibling module and flip ``LLM_PROVIDER``.
"""

from __future__ import annotations

import re

from app.core.cost import TokenUsage
from app.domain import fields as F
from app.llm.base import LLMClient, LLMMessage, LLMResult, ModelTier

_YEAR_RE = re.compile(r"\b(19|20)\d{2}\b")
_QUARTER_RE = re.compile(r"\bq([1-4])\b", re.IGNORECASE)


def _estimate_usage(*texts: str) -> TokenUsage:
    chars = sum(len(t) for t in texts)
    # ~4 chars/token is a serviceable rough estimate for accounting purposes.
    return TokenUsage(input_tokens=chars // 4, output_tokens=24)


def _last_user_text(messages: list[LLMMessage]) -> str:
    for m in reversed(messages):
        if m.role == "user":
            return m.content
    return ""


def _date_range_match(question: str) -> dict | None:
    """Build a ``$match`` on creation_date if the question names a year/quarter."""
    year_match = _YEAR_RE.search(question)
    if not year_match:
        return None
    year = int(year_match.group(0))
    quarter_match = _QUARTER_RE.search(question)
    if quarter_match:
        q = int(quarter_match.group(1))
        start_month = (q - 1) * 3 + 1
        end_month = start_month + 3
        start = f"{year:04d}-{start_month:02d}-01T00:00:00Z"
        end_year, end_m = (year + 1, 1) if end_month > 12 else (year, end_month)
        end = f"{end_year:04d}-{end_m:02d}-01T00:00:00Z"
    else:
        start = f"{year:04d}-01-01T00:00:00Z"
        end = f"{year + 1:04d}-01-01T00:00:00Z"
    return {
        F.CREATION_DATE: {
            "$gte": {"$date": start},
            "$lt": {"$date": end},
        }
    }


def _plan_pipeline(question: str) -> tuple[str, list[dict], str]:
    """Heuristically map a question to (operation, pipeline, rationale)."""
    q = question.lower()
    date_match = _date_range_match(question)

    # 1) Count of orders, optionally within a period.
    if ("how many" in q or "number of" in q or "count" in q) and "order" in q:
        pipeline: list[dict] = []
        if date_match:
            pipeline.append({"$match": date_match})
        pipeline.append({"$count": "order_count"})
        return "aggregate", pipeline, "Count orders, filtered by period if specified."

    # 2) Quarter (or period) with the highest spending.
    if ("highest" in q or "most" in q or "top" in q) and (
        "spend" in q or "spending" in q or "cost" in q
    ) and ("quarter" in q or "period" in q or "month" in q):
        pipeline = [
            {"$match": {F.CREATION_DATE: {"$ne": None}}},
            {
                "$group": {
                    "_id": {
                        "year": {"$year": f"${F.CREATION_DATE}"},
                        "quarter": {
                            "$ceil": {"$divide": [{"$month": f"${F.CREATION_DATE}"}, 3]}
                        },
                    },
                    "total_spend": {"$sum": f"${F.TOTAL_PRICE}"},
                    "order_count": {"$sum": 1},
                }
            },
            {"$sort": {"total_spend": -1}},
            {"$limit": 5},
        ]
        return "aggregate", pipeline, "Bucket spend by year/quarter and rank descending."

    # 3) Most frequently ordered line items.
    if ("most" in q or "top" in q or "frequent" in q) and (
        "item" in q or "line item" in q or "product" in q
    ):
        pipeline = [
            {
                "$group": {
                    "_id": f"${F.ITEM_NAME}",
                    "order_count": {"$sum": 1},
                    "total_quantity": {"$sum": f"${F.QUANTITY}"},
                    "total_spend": {"$sum": f"${F.TOTAL_PRICE}"},
                }
            },
            {"$sort": {"order_count": -1}},
            {"$limit": 10},
        ]
        return "aggregate", pipeline, "Group by item name and rank by order frequency."

    # 4) Total spend, optionally within a period.
    if ("total" in q or "sum" in q) and ("spend" in q or "spending" in q or "cost" in q):
        pipeline = []
        if date_match:
            pipeline.append({"$match": date_match})
        pipeline.append({"$group": {"_id": None, "total_spend": {"$sum": f"${F.TOTAL_PRICE}"}}})
        return "aggregate", pipeline, "Sum total_price, filtered by period if specified."

    # Fallback: a small, safe preview so the executor always has something valid.
    return "find", [], "No specific pattern matched; return a small sample for preview."


class MockLLMClient(LLMClient):
    """Heuristic provider that requires no API key and costs nothing."""

    def __init__(
        self, *, fast_model: str = "mock-fast", smart_model: str = "mock-smart"
    ) -> None:
        super().__init__(fast_model=fast_model, smart_model=smart_model)

    def complete(
        self,
        *,
        system: str,
        messages: list[LLMMessage],
        tier: ModelTier,
        max_tokens: int = 1024,
        temperature: float = 0.0,
    ) -> LLMResult:
        # Used by the synthesizer: produce a grounded, templated answer.
        question = _last_user_text(messages)
        text = (
            "Here is what I found based on the executed query. "
            "(Mock provider: this templated summary stands in for a real LLM's "
            "natural-language answer. The numbers above come from MongoDB.)"
        )
        if not question:
            text = "I need a question about the procurement data to help."
        return LLMResult(
            text=text,
            usage=_estimate_usage(system, question),
            model=self.model_for_tier(tier),
        )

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
        question = _last_user_text(messages)
        props = set((json_schema or {}).get("properties", {}).keys())
        usage = _estimate_usage(system, question)
        model = self.model_for_tier(tier)

        # Router classification request.
        if "category" in props:
            data = {"category": self._classify(question)}
            return data, LLMResult(text=str(data), usage=usage, model=model)

        # Decomposition request: the mock keeps everything as a single step.
        if "steps" in props:
            data = {"steps": [{"id": "s1", "question": question, "depends_on": []}]}
            return data, LLMResult(text=str(data), usage=usage, model=model)

        # Answer-synthesis request (answer + follow-up suggestions).
        if "answer" in props:
            data = {
                "answer": (
                    "Here is what I found based on the executed query. (Mock "
                    "provider: this stands in for a real LLM's natural-language "
                    "answer; the numbers come from MongoDB.)"
                ),
                "followups": [
                    "Break this down by department",
                    "Show the top 10",
                    "How does this compare to the previous year?",
                ],
            }
            return data, LLMResult(text=str(data), usage=usage, model=model)

        # Query-planning request.
        operation, pipeline, rationale = _plan_pipeline(question)
        data = {"operation": operation, "pipeline": pipeline, "rationale": rationale}
        return data, LLMResult(text=str(data), usage=usage, model=model)

    @staticmethod
    def _classify(question: str) -> str:
        q = question.lower().strip()
        if not q:
            return "smalltalk"
        # Word-level matching avoids false positives from substrings
        # (e.g. "hi" inside "which"/"highest").
        words = set(re.findall(r"[a-z']+", q))

        if {"hi", "hello", "hey", "thanks", "thank"} & words:
            return "smalltalk"
        if "help" in words or "capabilities" in words or "what can you" in q or "how do i" in q:
            return "help"

        data_signals = {
            "order", "orders", "spend", "spending", "cost", "costs", "price",
            "prices", "item", "items", "supplier", "suppliers", "department",
            "departments", "quarter", "quarterly", "month", "monthly", "year",
            "yearly", "total", "count", "purchase", "purchases", "bought",
            "most", "top", "average", "sum", "highest", "lowest", "many",
        }
        if (data_signals & words) or "how many" in q:
            return "data_query"
        return "out_of_scope"
