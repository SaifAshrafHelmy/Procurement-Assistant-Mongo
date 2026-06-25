"""Shared state for the agent graph.

LangGraph merges each node's returned dict into this state. Lists that need to
accumulate across nodes (``warnings``, ``cost_entries``) are read-and-returned
explicitly by the nodes rather than via reducers, to keep the flow obvious.
"""

from __future__ import annotations

from typing import Any, TypedDict


class AgentState(TypedDict, total=False):
    # --- input ---
    question: str
    history: list[dict[str, str]]  # prior turns: [{"role", "content"}]

    # --- routing ---
    category: str  # data_query | smalltalk | help | out_of_scope

    # --- decomposition (multi-part requests) ---
    steps: list[dict[str, Any]]        # sub-questions with dependencies
    sub_results: list[dict[str, Any]]  # per-step {question, pipeline, rows, error}
    is_multi: bool

    # --- query planning / execution ---
    operation: str  # aggregate | find
    pipeline: list[dict[str, Any]]
    rationale: str
    raw_results: list[dict[str, Any]]
    result_count: int
    limit_applied: int | None  # an auto-injected $limit, if any
    is_truncated: bool         # a large result was capped

    # --- control ---
    error: str | None
    retries: int
    warnings: list[str]

    # --- output ---
    answer: str
    followups: list[str]  # contextual next-question suggestions

    # --- observability ---
    cost_entries: list[dict[str, Any]]
