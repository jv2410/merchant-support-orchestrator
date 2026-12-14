"""Router agent: classifies the message and plans the specialists (structured output)."""

from app.agents.common import Deps, history_messages, track
from app.llm import degraded
from app.prompts import load_prompt
from app.state import GraphState, RouterDecision


def normalize(decision: RouterDecision) -> RouterDecision:
    """Keeps the router's plan (order included) within the collaboration rules: at most two
    specialists, each once; escalation alone; Support present for account questions and
    Knowledge present for product or web questions."""
    if decision.is_injection:
        return decision.model_copy(update={"intents": ["out_of_scope"], "plan": ["knowledge"]})
    if "human" in decision.intents:
        return decision.model_copy(update={"plan": ["escalation"]})
    plan = [p for p in dict.fromkeys(decision.plan) if p in ("knowledge", "support")]
    if "account" in decision.intents and "support" not in plan:
        plan.append("support")
    if {"product", "general_web"} & set(decision.intents) and "knowledge" not in plan:
        plan.append("knowledge")
    return decision.model_copy(update={"plan": plan[:2] or ["knowledge"]})


def route(state: GraphState, deps: Deps) -> dict:
    if deps.llm is None:
        return {
            "decision": normalize(degraded.route(state["message_masked"])),
            "mode": "degraded",
            "route": [*state.get("route", []), "router"],
        }
    _, prompt = load_prompt("router")
    messages = [{"role": "system", "content": prompt}, *history_messages(state)]
    messages.append({"role": "user", "content": state["message_masked"]})
    resp = deps.llm.complete(messages, agent="router", schema=RouterDecision)
    return {
        "decision": normalize(resp.parsed),
        "usage": track(state, resp),
        "route": [*state.get("route", []), "router"],
    }
