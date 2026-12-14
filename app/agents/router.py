"""Router agent: classifies the message and plans the specialists (structured output)."""

from app.agents.common import Deps, history_messages, track
from app.llm import degraded
from app.prompts import load_prompt
from app.state import GraphState, RouterDecision


def normalize(decision: RouterDecision) -> RouterDecision:
    """Enforces the collaboration rule: Support first for account questions, and Knowledge
    never planned after Support (it runs through Support's follow-up instead)."""
    plan = list(dict.fromkeys(decision.plan))
    if decision.is_injection:
        return decision.model_copy(update={"intents": ["out_of_scope"], "plan": ["knowledge"]})
    if "human" in decision.intents:
        plan = ["escalation"]
    elif "account" in decision.intents:
        plan = ["support"]
    elif "support" in plan:
        plan = ["support"]
    return decision.model_copy(update={"plan": plan or ["knowledge"]})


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
