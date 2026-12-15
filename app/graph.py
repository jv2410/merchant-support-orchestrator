"""The orchestration graph (LangGraph): explicit routing between the agents."""

import os

from langgraph.graph import END, START, StateGraph

from app.agents import escalation, guard, knowledge, memory, router, support, synthesizer, verifier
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
    if state.get("blocked"):
        return "synthesizer"
    if state.get("mode") != "degraded" and memory.needs_rewrite(state):
        return "memory"  # a follow-up that needs the conversation: rewrite it first
    return "router"


def after_guard_memory(state: GraphState) -> str:
    """The rewritten message passed the guard again; blocked → the standard refusal."""
    return "synthesizer" if state.get("blocked") else "router"


def after_router(state: GraphState) -> str:
    decision = state["decision"]
    if decision.is_injection or decision.intents == ["out_of_scope"]:
        return "synthesizer"
    if decision.confidence < LOW_CONFIDENCE:
        return "escalation"
    return decision.plan[0]


def _ablated(name: str) -> bool:
    """Measurement switches (ABLATION_NO_VERIFIER, ABLATION_NO_REPLAN); off in normal runs."""
    return os.getenv(f"ABLATION_NO_{name}") == "1"


def _ran(state: GraphState, node: str) -> bool:
    return node in state.get("route", [])


def _pending(state: GraphState, node: str) -> bool:
    """A specialist in the router's plan that has not run yet (each runs at most once)."""
    return node in state["decision"].plan and not _ran(state, node)


def after_support(state: GraphState) -> str:
    """Support → Knowledge: when the data asks for an official explanation (follow-up decided
    in code) or the router planned Knowledge second."""
    if _ablated("REPLAN"):
        return "synthesizer"
    if not _ran(state, "knowledge") and (
        state.get("followup_query") or _pending(state, "knowledge")
    ):
        return "knowledge"
    return "synthesizer"


def after_answer(state: GraphState) -> str:
    """Knowledge → Support (one hop, decided in code): the question also needs the merchant's
    own data and Support has not run yet."""
    if _ablated("REPLAN"):
        return "synthesizer"
    decision = state["decision"]
    needs_account = "account" in decision.intents or "support" in decision.plan
    if needs_account and not _ran(state, "support") and not state.get("escalate_reason"):
        return "support"
    return "synthesizer"


def after_knowledge(state: GraphState) -> str:
    """RAG answers go through the verifier; web, 'not found' and degraded extracts do not."""
    drafts = state.get("drafts", [])
    if (
        not _ablated("VERIFIER")
        and state.get("mode") != "degraded"
        and state.get("passages")
        and drafts
        and (drafts[-1] != TEMPLATES["not_found"])
    ):
        return "verifier"
    return after_answer(state)


def after_verifier(state: GraphState) -> str:
    verdict = state.get("verdict")
    if verdict is None or verdict.grounded:
        return after_answer(state)
    return "escalation" if state.get("escalate_reason") else "knowledge"


def build_graph(deps: Deps, on_node=None):
    g = StateGraph(GraphState)
    g.add_node("guard", traced("guard", guard_node, on_node))
    g.add_node("router", traced("router", lambda s: router.route(s, deps), on_node))
    g.add_node("memory", traced("memory", lambda s: memory.rewrite(s, deps), on_node))
    g.add_node("knowledge", traced("knowledge", lambda s: knowledge.answer(s, deps), on_node))
    g.add_node("support", traced("support", lambda s: support.resolve(s, deps), on_node))
    g.add_node("escalation", traced("escalation", lambda s: escalation.escalate(s, deps), on_node))
    g.add_node("verifier", traced("verifier", lambda s: verifier.verify(s, deps), on_node))
    g.add_node(
        "synthesizer", traced("synthesizer", lambda s: synthesizer.synthesize(s, deps), on_node)
    )

    g.add_edge(START, "guard")
    g.add_conditional_edges("guard", after_guard, ["router", "memory", "synthesizer"])
    g.add_conditional_edges("memory", after_guard_memory, ["router", "synthesizer"])
    g.add_conditional_edges(
        "router",
        after_router,
        ["knowledge", "support", "escalation", "synthesizer"],
    )
    g.add_conditional_edges("support", after_support, ["knowledge", "synthesizer"])
    g.add_conditional_edges("knowledge", after_knowledge, ["verifier", "support", "synthesizer"])
    g.add_conditional_edges(
        "verifier", after_verifier, ["synthesizer", "knowledge", "support", "escalation"]
    )
    g.add_edge("escalation", "synthesizer")
    g.add_edge("synthesizer", END)
    return g.compile()
