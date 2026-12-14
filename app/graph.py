"""The orchestration graph (LangGraph): explicit routing between the agents."""

from langgraph.graph import END, START, StateGraph

from app.agents import escalation, knowledge, router, support, synthesizer
from app.agents.common import Deps
from app.state import GraphState


def after_router(state: GraphState) -> str:
    decision = state["decision"]
    if decision.is_injection or decision.intents == ["out_of_scope"]:
        return "synthesizer"
    return decision.plan[0]


def after_support(state: GraphState) -> str:
    return "knowledge" if state.get("followup_query") else "synthesizer"


def build_graph(deps: Deps, checkpointer=None):
    g = StateGraph(GraphState)
    g.add_node("router", lambda s: router.route(s, deps))
    g.add_node("knowledge", lambda s: knowledge.answer(s, deps))
    g.add_node("support", lambda s: support.resolve(s, deps))
    g.add_node("escalation", lambda s: escalation.escalate(s, deps))
    g.add_node("synthesizer", lambda s: synthesizer.synthesize(s, deps))

    g.add_edge(START, "router")
    g.add_conditional_edges(
        "router",
        after_router,
        ["knowledge", "support", "escalation", "synthesizer"],
    )
    g.add_conditional_edges("support", after_support, ["knowledge", "synthesizer"])
    g.add_edge("knowledge", "synthesizer")
    g.add_edge("escalation", "synthesizer")
    g.add_edge("synthesizer", END)
    return g.compile(checkpointer=checkpointer)
