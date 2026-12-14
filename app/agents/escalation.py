"""Escalation agent: hands the conversation to a human operator.

Core version: acknowledges the handoff. Persistent tickets, pausing and
resuming with the operator's reply come in T17.
"""

from app.state import GraphState


def escalate(state: GraphState, deps) -> dict:
    return {
        "drafts": [
            *state.get("drafts", []),
            "I'm forwarding your request to a human agent, who will reply in this conversation.",
        ],
        "route": [*state.get("route", []), "escalation"],
    }
