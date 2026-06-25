"""Agent graph nodes and routing functions.

Each node receives the current ``AgentState`` plus the ``AgentContext`` (deps)
and returns a partial state update. Routing functions inspect the state to pick
the next node, implementing the bounded self-correction loop.
"""

from __future__ import annotations

import json
import re

from app.agent.context import AgentContext
from app.agent.execution import execute_pipeline
from app.agent.multistep import decompose, run_single_query
from app.agent.prompts import (
    HELP_MESSAGE,
    OUT_OF_SCOPE_MESSAGE,
    PLANNER_SCHEMA,
    ROUTER_SCHEMA,
    ROUTER_SYSTEM,
    SMALLTALK_MESSAGE,
    SYNTHESIZER_SCHEMA,
    SYNTHESIZER_SYSTEM,
    planner_system,
)
from app.agent.state import AgentState
from app.agent.validation import validate_query
from app.core.cost import TokenUsage, estimate_cost_usd
from app.core.logging import get_logger
from app.llm.base import LLMMessage, LLMResult, ModelTier

logger = get_logger(__name__)

# Max rows handed to the synthesizer LLM — caps output-echo token cost.
_MAX_SYNTHESIS_ROWS = 50


def _cost_entry(node: str, result: LLMResult) -> dict:
    return {
        "node": node,
        "model": result.model,
        "usage": result.usage.as_dict()
        if isinstance(result.usage, TokenUsage)
        else dict(result.usage),
        "cost_usd": estimate_cost_usd(result.model, result.usage),
    }


def _append_cost(state: AgentState, node: str, result: LLMResult) -> list[dict]:
    return [*state.get("cost_entries", []), _cost_entry(node, result)]


def _planner_messages(state: AgentState) -> list[LLMMessage]:
    msgs = [
        LLMMessage(role=h["role"], content=h["content"])
        for h in state.get("history", [])
    ]
    msgs.append(LLMMessage(role="user", content=state["question"]))
    return msgs


# ------------------------------------------------------------------- nodes ---


def router_node(state: AgentState, ctx: AgentContext) -> dict:
    # Include the last turn (truncated) so short follow-ups ("which one?",
    # "what about 2013?", "why?") are classified in context, not in isolation.
    recent = [
        LLMMessage(role=h["role"], content=h["content"][:300])
        for h in state.get("history", [])[-2:]
    ]
    messages = [*recent, LLMMessage(role="user", content=state["question"])]
    data, result = ctx.llm.complete_json(
        system=ROUTER_SYSTEM,
        messages=messages,
        tier=ModelTier.FAST,
        json_schema=ROUTER_SCHEMA,
        max_tokens=1024*8,
    )
    category = data.get("category", "data_query")
    logger.info("Routed question to category=%s", category)
    return {"category": category, "cost_entries": _append_cost(state, "router", result)}


def direct_answer_node(state: AgentState, ctx: AgentContext) -> dict:
    messages = {
        "help": HELP_MESSAGE,
        "smalltalk": SMALLTALK_MESSAGE,
        "out_of_scope": OUT_OF_SCOPE_MESSAGE,
    }
    return {"answer": messages.get(state.get("category", ""), OUT_OF_SCOPE_MESSAGE)}


def decompose_node(state: AgentState, ctx: AgentContext) -> dict:
    steps, result = decompose(ctx, state["question"], state.get("history", []))
    logger.info("Decomposed into %d step(s)", len(steps))
    return {"steps": steps, "cost_entries": _append_cost(state, "decompose", result)}


def multi_step_node(state: AgentState, ctx: AgentContext) -> dict:
    """Run each sub-question in dependency order, feeding results forward."""
    steps = state.get("steps", [])
    resolved: dict[str, list] = {}
    sub_results: list[dict] = []
    cost_entries = list(state.get("cost_entries", []))

    for step in steps:
        dep_lines = [
            f"- ({dep}) {json.dumps(resolved[dep][:10], default=str)}"
            for dep in step.get("depends_on", [])
            if dep in resolved
        ]
        res = run_single_query(
            ctx, step["question"], "\n".join(dep_lines), ctx.settings.agent_max_retries
        )
        cost_entries.extend(res.get("cost_entries", []))
        resolved[step["id"]] = res["rows"]
        sub_results.append(
            {
                "id": step["id"],
                "question": step["question"],
                "pipeline": res["pipeline"],
                "rows": res["rows"],
                "row_count": len(res["rows"]),
                "error": res.get("error"),
            }
        )

    # Surface the per-step plan in the "show query & data" panel (transparency).
    panel = [
        {
            "step": s["id"],
            "question": s["question"],
            "rows_returned": s["row_count"],
            "pipeline": s["pipeline"],
        }
        for s in sub_results
    ]
    return {
        "sub_results": sub_results,
        "pipeline": panel,
        "raw_results": [],
        "result_count": sum(s["row_count"] for s in sub_results),
        "is_multi": True,
        "cost_entries": cost_entries,
    }


def planner_node(state: AgentState, ctx: AgentContext) -> dict:
    retries = state.get("retries", 0)
    messages = _planner_messages(state)

    # On a retry, feed the prior failure back so the model can self-correct.
    if state.get("error"):
        retries += 1
        messages.append(
            LLMMessage(
                role="user",
                content=(
                    f"The previous query failed with: {state['error']}. "
                    "Produce a corrected, read-only query."
                ),
            )
        )
        logger.info("Planner retry #%d after error: %s", retries, state["error"])

    data, result = ctx.llm.complete_json(
        system=planner_system(ctx.schema_text),
        messages=messages,
        tier=ModelTier.SMART,
        json_schema=PLANNER_SCHEMA,
        max_tokens=1024*8,
    )
    return {
        "operation": data.get("operation", "aggregate"),
        "pipeline": data.get("pipeline", []),
        "rationale": data.get("rationale", ""),
        "retries": retries,
        "error": None,
        "cost_entries": _append_cost(state, "planner", result),
    }


def validator_node(state: AgentState, ctx: AgentContext) -> dict:
    if state.get("operation") == "unsupported":
        # The planner judged the question unanswerable from the schema; no query to run.
        return {"error": None}
    res = validate_query(
        state.get("operation", "aggregate"),
        state.get("pipeline", []),
        known_fields=ctx.known_fields,
        result_limit=ctx.settings.query_result_limit,
    )
    warnings = [*state.get("warnings", []), *res.warnings]
    if not res.ok:
        logger.info("Validation failed: %s", res.errors)
        return {"error": "; ".join(res.errors), "warnings": warnings}
    return {
        "pipeline": res.pipeline,
        "error": None,
        "warnings": warnings,
        "limit_applied": res.limit_applied,
    }


def executor_node(state: AgentState, ctx: AgentContext) -> dict:
    try:
        docs = execute_pipeline(
            ctx.collection,
            state["pipeline"],
            timeout_ms=ctx.settings.query_timeout_ms,
        )
    except Exception as exc:  # noqa: BLE001 - surface any DB error to the retry loop
        logger.info("Execution error: %s", exc)
        return {"error": f"{type(exc).__name__}: {exc}"}
    # We "hit the cap" only when an auto-injected $limit bounded a large result.
    limit_applied = state.get("limit_applied")
    is_truncated = bool(limit_applied) and len(docs) >= limit_applied
    return {
        "raw_results": docs,
        "result_count": len(docs),
        "is_truncated": is_truncated,
        "error": None,
    }


def _synthesize_multi(state: AgentState, ctx: AgentContext) -> dict:
    """Combine the sub-question results of a decomposed request into one answer."""
    blocks = []
    for s in state["sub_results"]:
        rows = s["rows"][:_MAX_SYNTHESIS_ROWS]
        if s.get("error"):
            blocks.append(f"Sub-question: {s['question']}\n(could not be answered: {s['error']})")
        else:
            blocks.append(f"Sub-question: {s['question']}\nResults (JSON): {json.dumps(rows, default=str)}")
    payload = "\n\n".join(blocks)
    messages = [
        LLMMessage(
            role="user",
            content=(
                f"The user's overall question was: {state['question']}\n\n"
                "It was answered in parts. Using ONLY the sub-results below, write one "
                "cohesive answer that addresses EVERY part (label or order them clearly). "
                "If a part could not be answered, say so briefly.\n\n" + payload
            ),
        )
    ]
    data, result = ctx.llm.complete_json(
        system=SYNTHESIZER_SYSTEM,
        messages=messages,
        tier=ModelTier.SMART,
        json_schema=SYNTHESIZER_SCHEMA,
        max_tokens=900,
    )
    raw_answer = data.get("answer")
    if isinstance(raw_answer, str) and raw_answer.strip():
        answer = raw_answer
    elif isinstance(raw_answer, dict) and isinstance(raw_answer.get("answer"), str):
        answer = raw_answer["answer"]
    else:
        answer = "Here is what I found across the parts of your question."
    followups = [f for f in (data.get("followups") or []) if isinstance(f, str) and f.strip()][:3]
    return {
        "answer": answer,
        "followups": followups,
        "cost_entries": _append_cost(state, "synthesizer", result),
    }


def synthesizer_node(state: AgentState, ctx: AgentContext) -> dict:
    if state.get("operation") == "unsupported":
        reason = (state.get("rationale") or "the dataset doesn't contain that information").rstrip(".")
        return {
            "answer": (
                f"I can't answer that from this dataset: {reason}. "
                "It covers purchase orders, suppliers, departments, items, quantities, "
                "unit/total prices, dates, fiscal year, and acquisition type/method "
                "for 2012-2015."
            ),
            "raw_results": [],
            "result_count": 0,
        }
    if state.get("error"):
        return {
            "answer": (
                "I couldn't construct a reliable query for that question. "
                "Try rephrasing or adding detail (for example, a year, quarter, "
                "department, or supplier)."
            )
        }

    # Multi-step: combine all sub-question results into one answer.
    if state.get("sub_results"):
        return _synthesize_multi(state, ctx)

    results = state.get("raw_results", [])
    payload = json.dumps(results[:_MAX_SYNTHESIS_ROWS], default=str)
    notes: list[str] = []
    if state.get("rationale"):
        # Lets the answer surface any interpretation/assumption the planner made
        # (e.g. "last year" -> 2014, the latest complete calendar year).
        notes.append(f"[how the query was built: {state['rationale']}]")
    if state.get("is_truncated"):
        notes.append(
            f"[results truncated: showing the first {state.get('result_count')} rows "
            "(capped); present this as a top/first-N list, not the complete set.]"
        )
    note = ("\n\n" + "\n".join(notes)) if notes else ""
    messages = [
        LLMMessage(
            role="user",
            content=f"Question: {state['question']}\n\nQuery results (JSON):\n{payload}{note}",
        )
    ]
    # One structured call produces both the answer and contextual follow-up
    # suggestions — no extra LLM round-trip, so it stays cost-neutral.
    data, result = ctx.llm.complete_json(
        system=SYNTHESIZER_SYSTEM,
        messages=messages,
        tier=ModelTier.SMART,
        json_schema=SYNTHESIZER_SCHEMA,
        max_tokens=1024*8,
    )
    # JSON mode guarantees valid JSON but not the schema's types, so the model
    # can occasionally return "answer" as a nested object — coerce to a string
    # so it never reaches (and breaks) the API response model.
    raw_answer = data.get("answer")
    if isinstance(raw_answer, str) and raw_answer.strip():
        answer = raw_answer
    elif isinstance(raw_answer, dict) and isinstance(raw_answer.get("answer"), str):
        # Model double-nested {"answer": {"answer": "..."}} — unwrap it.
        answer = raw_answer["answer"]
    elif raw_answer is not None:
        # Don't leak raw JSON to the user; the data is still in the query panel.
        answer = "I found results, but couldn't format the answer reliably — see the query panel below."
    else:
        answer = result.text or "Here is what I found."
    followups = [f for f in (data.get("followups") or []) if isinstance(f, str) and f.strip()][:3]
    return {
        "answer": answer,
        "followups": followups,
        "cost_entries": _append_cost(state, "synthesizer", result),
    }


# --------------------------------------------------------------- routing -----


# Only attempt decomposition when the prompt plausibly has multiple parts. Simple
# single questions skip it entirely, preserving the exact single-query behavior
# (and avoiding an extra LLM call). A miss here just falls back to the single path.
_MULTIPART_RE = re.compile(r"\b(and|then|also|plus|as well as)\b", re.IGNORECASE)
# "between X and Y" is a range, not two requests — ignore that 'and'.
_BETWEEN_AND_RE = re.compile(r"between\b.*?\band\b", re.IGNORECASE)


def _looks_multipart(question: str) -> bool:
    q = _BETWEEN_AND_RE.sub(" ", question)
    return question.count("?") > 1 or ";" in q or bool(_MULTIPART_RE.search(q))


def route_after_router(state: AgentState) -> str:
    if state.get("category") != "data_query":
        return "direct_answer"
    return "decompose" if _looks_multipart(state.get("question", "")) else "planner"


def route_after_decompose(state: AgentState) -> str:
    # One sub-question -> the normal single-query path (unchanged); many -> multi-step.
    return "multi_step" if len(state.get("steps", [])) > 1 else "planner"


def route_after_validator(state: AgentState, *, max_retries: int) -> str:
    if state.get("operation") == "unsupported":
        return "synthesizer"
    if state.get("error"):
        return "planner" if state.get("retries", 0) < max_retries else "synthesizer"
    return "executor"


def route_after_executor(state: AgentState, *, max_retries: int) -> str:
    if state.get("error"):
        return "planner" if state.get("retries", 0) < max_retries else "synthesizer"
    return "synthesizer"
