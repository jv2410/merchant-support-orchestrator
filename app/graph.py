"""The orchestration graph (LangGraph): explicit routing between the agents."""

from langgraph.graph import END, START, StateGraph

from app.agents import escalation, guard, knowledge, router, support, synthesizer, verifier
from app.agents.common import TEMPLATES, Deps
from app.observability import traced
from app.state import GraphState

LOW_CONFIDENCE = 0.4  # below this the router's classification goes to a human


def guard_node(state: GraphState) -> dict:
    result = guard.run_guard(state.get("message_raw", ""))
    return {
        "message_raw": "",  # PII never travels further than this node
        "message_masked": result.masked,
        "blocked": result.blocked,
        "block_reason": result.reason,
        "route": [*state.get("route", []), "guard"],
    }


def after_guard(state: GraphState) -> str:
    return "synthesizer" if state.get("blocked") else "router"


def after_router(state: GraphState) -> str:
    decision = state["decision"]
    if decision.is_injection or decision.intents == ["out_of_scope"]:
        return "synthesizer"
    if decision.confidence < LOW_CONFIDENCE:
        return "escalation"
    return decision.plan[0]


def after_support(state: GraphState) -> str:
    return "knowledge" if state.get("followup_query") else "synthesizer"


def after_knowledge(state: GraphState) -> str:
    """RAG answers go through the verifier; web, 'not found' and degraded extracts do not."""
    drafts = state.get("drafts", [])
    if state.get("mode") == "degraded":
        return "synthesizer"
    if state.get("passages") and drafts and drafts[-1] != TEMPLATES["not_found"]:
        return "verifier"
    return "synthesizer"


def build_graph(deps: Deps, checkpointer=None):
    g = StateGraph(GraphState)
    g.add_node("guard", traced("guard", guard_node))
    g.add_node("router", traced("router", lambda s: router.route(s, deps)))
    g.add_node("knowledge", traced("knowledge", lambda s: knowledge.answer(s, deps)))
    g.add_node("support", traced("support", lambda s: support.resolve(s, deps)))
    g.add_node("escalation", traced("escalation", lambda s: escalation.escalate(s, deps)))
    g.add_node("verifier", traced("verifier", lambda s: verifier.verify(s, deps)))
    g.add_node("synthesizer", traced("synthesizer", lambda s: synthesizer.synthesize(s, deps)))

    g.add_edge(START, "guard")
    g.add_conditional_edges("guard", after_guard, ["router", "synthesizer"])
    g.add_conditional_edges(
        "router",
        after_router,
        ["knowledge", "support", "escalation", "synthesizer"],
    )
    g.add_conditional_edges("support", after_support, ["knowledge", "synthesizer"])
    g.add_conditional_edges("knowledge", after_knowledge, ["verifier", "synthesizer"])
    g.add_conditional_edges(
        "verifier", verifier.after_verifier, ["synthesizer", "knowledge", "escalation"]
    )
    g.add_edge("escalation", "synthesizer")
    g.add_edge("synthesizer", END)
    return g.compile(checkpointer=checkpointer)
