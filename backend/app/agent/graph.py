"""LangGraph assembly for the procurement agent.

Flow:
    router ─(data_query)→ decompose ─(1 step)→ planner → validator → executor ─┐
       │                      │                    ▲          │               │
    (other)              (many steps)              └──retry────┴───────────────┤
       ▼                      ▼                                                │
   direct_answer → END    multi_step ──────────────────────────► synthesizer → END

A constrained graph (rather than a free-form ReAct loop) guarantees that every
data answer passes through a *real executed query*. The decompose step splits
multi-part requests into sub-questions; single requests pass straight through.
"""

from __future__ import annotations

from langgraph.graph import END, StateGraph

from app.agent.context import AgentContext
from app.agent.nodes import (
    decompose_node,
    direct_answer_node,
    executor_node,
    multi_step_node,
    planner_node,
    route_after_decompose,
    route_after_executor,
    route_after_router,
    route_after_validator,
    router_node,
    synthesizer_node,
    validator_node,
)
from app.agent.state import AgentState


def build_agent_graph(ctx: AgentContext):
    """Compile the agent graph with dependencies bound to each node."""
    max_retries = ctx.settings.agent_max_retries
    graph = StateGraph(AgentState)

    graph.add_node("router", lambda s: router_node(s, ctx))
    graph.add_node("direct_answer", lambda s: direct_answer_node(s, ctx))
    graph.add_node("decompose", lambda s: decompose_node(s, ctx))
    graph.add_node("multi_step", lambda s: multi_step_node(s, ctx))
    graph.add_node("planner", lambda s: planner_node(s, ctx))
    graph.add_node("validator", lambda s: validator_node(s, ctx))
    graph.add_node("executor", lambda s: executor_node(s, ctx))
    graph.add_node("synthesizer", lambda s: synthesizer_node(s, ctx))

    graph.set_entry_point("router")
    graph.add_conditional_edges(
        "router",
        route_after_router,
        {"decompose": "decompose", "planner": "planner", "direct_answer": "direct_answer"},
    )
    graph.add_edge("direct_answer", END)
    graph.add_conditional_edges(
        "decompose",
        route_after_decompose,
        {"planner": "planner", "multi_step": "multi_step"},
    )
    graph.add_edge("multi_step", "synthesizer")
    graph.add_edge("planner", "validator")
    graph.add_conditional_edges(
        "validator",
        lambda s: route_after_validator(s, max_retries=max_retries),
        {"executor": "executor", "planner": "planner", "synthesizer": "synthesizer"},
    )
    graph.add_conditional_edges(
        "executor",
        lambda s: route_after_executor(s, max_retries=max_retries),
        {"planner": "planner", "synthesizer": "synthesizer"},
    )
    graph.add_edge("synthesizer", END)

    return graph.compile()
