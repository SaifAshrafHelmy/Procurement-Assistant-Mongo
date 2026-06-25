"""Query decomposition (plan-and-execute) for multi-part prompts.

A single MongoDB pipeline can answer "X and how many and total" when the parts share
one grouping, but not "which quarter had the highest spend AND its top 3 suppliers"
(two different groupings, one depending on the other). This module:

1. ``decompose`` — asks the LLM to split a request into the fewest sub-questions,
   each answerable by one aggregation, with dependencies between them.
2. ``run_single_query`` — plans + validates + executes one sub-question (with the
   existing safety/retry logic), optionally given the concrete results of the
   sub-questions it depends on.

The orchestration (running steps in dependency order, feeding results forward) lives
in ``multi_step_node`` in ``nodes.py``.
"""

from __future__ import annotations

from app.agent.context import AgentContext
from app.agent.execution import execute_pipeline
from app.agent.prompts import (
    DECOMPOSE_SCHEMA,
    DECOMPOSE_SYSTEM,
    PLANNER_SCHEMA,
    planner_system,
)
from app.agent.validation import validate_query
from app.core.cost import TokenUsage, estimate_cost_usd
from app.core.logging import get_logger
from app.llm.base import LLMMessage, LLMResult, ModelTier

logger = get_logger(__name__)

MAX_STEPS = 5


def cost_entry(node: str, result: LLMResult) -> dict:
    usage = result.usage.as_dict() if isinstance(result.usage, TokenUsage) else dict(result.usage)
    return {
        "node": node,
        "model": result.model,
        "usage": usage,
        "cost_usd": estimate_cost_usd(result.model, result.usage),
    }


def decompose(
    ctx: AgentContext, question: str, history: list[dict[str, str]]
) -> tuple[list[dict], LLMResult]:
    """Split a request into ordered sub-questions. Single requests -> one step."""
    messages = [
        LLMMessage(role=h["role"], content=h["content"][:300]) for h in history[-2:]
    ]
    messages.append(LLMMessage(role="user", content=question))
    data, result = ctx.llm.complete_json(
        system=DECOMPOSE_SYSTEM,
        messages=messages,
        tier=ModelTier.FAST,
        json_schema=DECOMPOSE_SCHEMA,
        max_tokens=400,
    )

    steps: list[dict] = []
    for i, raw in enumerate((data.get("steps") or [])[:MAX_STEPS], start=1):
        if not isinstance(raw, dict):
            continue
        q = raw.get("question")
        if not isinstance(q, str) or not q.strip():
            continue
        steps.append(
            {
                "id": raw.get("id") or f"s{i}",
                "question": q.strip(),
                "depends_on": [d for d in (raw.get("depends_on") or []) if isinstance(d, str)],
            }
        )
    if not steps:  # fall back to treating the whole thing as one query
        steps = [{"id": "s1", "question": question, "depends_on": []}]
    return steps, result


def run_single_query(
    ctx: AgentContext, question: str, dep_context: str, max_retries: int
) -> dict:
    """Plan -> validate -> execute one sub-question, with bounded retries.

    Returns {pipeline, rows, error, cost_entries}. ``dep_context`` carries the concrete
    results of earlier steps so a dependent sub-question can use real values.
    """
    cost_entries: list[dict] = []
    error: str | None = None
    pipeline: list = []
    attempt = 0

    while attempt <= max_retries:
        content = question
        if dep_context:
            content += f"\n\nConcrete results from earlier steps (use these values):\n{dep_context}"
        messages = [LLMMessage(role="user", content=content)]
        if error:
            messages.append(
                LLMMessage(
                    role="user",
                    content=f"The previous query failed with: {error}. Produce a corrected, read-only query.",
                )
            )

        data, result = ctx.llm.complete_json(
            system=planner_system(ctx.schema_text),
            messages=messages,
            tier=ModelTier.SMART,
            json_schema=PLANNER_SCHEMA,
            max_tokens=800,
        )
        cost_entries.append(cost_entry("sub_planner", result))

        operation = data.get("operation", "aggregate")
        pipeline = data.get("pipeline", [])
        if operation == "unsupported":
            return {
                "pipeline": [],
                "rows": [],
                "error": f"unsupported: {data.get('rationale', '')}",
                "cost_entries": cost_entries,
            }

        res = validate_query(
            operation,
            pipeline,
            known_fields=ctx.known_fields,
            result_limit=ctx.settings.query_result_limit,
        )
        if not res.ok:
            error = "; ".join(res.errors)
            attempt += 1
            continue
        try:
            rows = execute_pipeline(
                ctx.collection, res.pipeline, timeout_ms=ctx.settings.query_timeout_ms
            )
            return {"pipeline": res.pipeline, "rows": rows, "error": None, "cost_entries": cost_entries}
        except Exception as exc:  # noqa: BLE001 - surface to retry loop
            error = f"{type(exc).__name__}: {exc}"
            attempt += 1

    return {"pipeline": pipeline, "rows": [], "error": error, "cost_entries": cost_entries}
