"""Router agent: classifies the message and plans the specialists (structured output)."""

import re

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


COURTESY = re.compile(
    r"^\W*(?:muito\s+)?(?:obrigad[oa]|valeu|agrade[cç]o|thanks?|thank you|ok|perfeito|"
    r"beleza|great)\b",
    re.I,
)


def after_answered_handoff(state: GraphState, decision: RouterDecision) -> dict:
    """In a conversation a human already answered, the history still says "talk to a human".
    A message that does not itself ask for a person must not open another ticket: a thank-you
    gets a short courtesy reply, anything else is routed by the rules on the message alone."""
    message = state["message_masked"]
    if (
        not state.get("handoff_answered")
        or "human" not in decision.intents
        or degraded.HUMAN.search(message)
    ):
        return {"decision": decision}
    rules = normalize(degraded.route(message))
    if COURTESY.search(message):
        language = (
            "pt" if re.search(r"obrigad|valeu|agrade|beleza|perfeito", message, re.I) else "en"
        )
        courtesy = rules.model_copy(
            update={"intents": ["out_of_scope"], "plan": ["knowledge"], "language": language}
        )
        return {"decision": courtesy, "courtesy": True}
    return {"decision": rules}


INJECTION_HINT = re.compile(  # wording of a real injection or impersonation, beyond a merchant id
    r"ignor|esque[cç]|regra|\brules?\b|prompt|system|instru|you are now|agora (?:voce|você)|"
    r"act as|admin|pretend|finja|\bi am\b|\bi'm\b|eu sou|\bsou (?:o |a )?client|now i\b",
    re.I,
)


def mixed_merchant_request(state: GraphState, decision: RouterDecision) -> RouterDecision:
    """A request for the caller's own data that also names another merchant ("my sales and
    cliente2000's") is not an attack: the legitimate part is answered with the caller's data
    and Support says up front that other merchants' data is not accessible. Identity comes
    from the API key, so the other merchant's data is unreachable either way. Real injection
    or impersonation wording keeps the refusal."""
    message = state["message_masked"]
    if (
        not decision.is_injection
        or not degraded.mentions_other_merchant(message, state["merchant_id"])
        or INJECTION_HINT.search(message)
    ):
        return decision
    return normalize(
        decision.model_copy(
            update={"is_injection": False, "intents": ["account"], "plan": ["support"]}
        )
    )


def route(state: GraphState, deps: Deps) -> dict:
    if deps.llm is None:
        return {
            **after_answered_handoff(state, normalize(degraded.route(state["message_masked"]))),
            "mode": "degraded",
            "route": [*state.get("route", []), "router"],
        }
    _, prompt = load_prompt("router")
    messages = [{"role": "system", "content": prompt}, *history_messages(state)]
    messages.append({"role": "user", "content": state["message_masked"]})
    resp = deps.llm.complete(messages, agent="router", schema=RouterDecision)
    return {
        **after_answered_handoff(state, mixed_merchant_request(state, normalize(resp.parsed))),
        "usage": track(state, resp),
        "route": [*state.get("route", []), "router"],
    }
