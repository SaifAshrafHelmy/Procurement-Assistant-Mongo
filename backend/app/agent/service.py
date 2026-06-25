"""High-level agent service: the façade the API depends on."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.agent.context import AgentContext
from app.agent.graph import build_agent_graph
from app.agent.state import AgentState
from app.core.cost import TokenUsage
from app.core.logging import get_logger

logger = get_logger(__name__)


def _summarize_cost(entries: list[dict]) -> dict:
    total = TokenUsage()
    for e in entries:
        u = e.get("usage", {})
        total = total + TokenUsage(
            input_tokens=u.get("input_tokens", 0),
            output_tokens=u.get("output_tokens", 0),
            cached_input_tokens=u.get("cached_input_tokens", 0),
        )
    return {
        "total_usage": total.as_dict(),
        "total_cost_usd": round(sum(e.get("cost_usd", 0.0) for e in entries), 6),
        "llm_calls": len(entries),
        "by_node": entries,
    }


@dataclass
class AgentAnswer:
    answer: str
    category: str | None
    operation: str | None
    pipeline: list[dict[str, Any]] | None
    rationale: str | None
    results: list[dict[str, Any]]
    result_count: int
    retries: int
    warnings: list[str]
    cost: dict[str, Any]
    followups: list[str]
    is_truncated: bool = False

    def as_dict(self) -> dict:
        return self.__dict__


class ProcurementAgent:
    """Wraps the compiled graph and exposes a simple ``answer`` method."""

    def __init__(self, ctx: AgentContext) -> None:
        self.ctx = ctx
        self.graph = build_agent_graph(ctx)

    def answer(
        self, question: str, history: list[dict[str, str]] | None = None
    ) -> AgentAnswer:
        initial: AgentState = {
            "question": question,
            "history": history or [],
            "retries": 0,
            "warnings": [],
            "cost_entries": [],
            "error": None,
        }
        try:
            # recursion_limit is a hard backstop on total node executions, in
            # addition to the agent's own bounded retry loop.
            final = self.graph.invoke(initial, config={"recursion_limit": 20})
        except Exception as exc:  # noqa: BLE001 - never let one request hang/500
            logger.exception("Agent run failed: %s", exc)
            return AgentAnswer(
                answer=(
                    "Sorry — I couldn't complete that request. Please try again "
                    "or rephrase your question."
                ),
                category=None,
                operation=None,
                pipeline=None,
                rationale=None,
                results=[],
                result_count=0,
                retries=0,
                warnings=[f"agent_error: {type(exc).__name__}"],
                cost={},
                followups=[],
            )
        return AgentAnswer(
            answer=final.get("answer", ""),
            category=final.get("category"),
            operation=final.get("operation"),
            pipeline=final.get("pipeline"),
            rationale=final.get("rationale"),
            results=final.get("raw_results", []),
            result_count=final.get("result_count", 0),
            retries=final.get("retries", 0),
            warnings=final.get("warnings", []),
            cost=_summarize_cost(final.get("cost_entries", [])),
            followups=final.get("followups", []),
            is_truncated=final.get("is_truncated", False),
        )
