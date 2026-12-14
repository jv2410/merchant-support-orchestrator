"""Escalation agent: hands the conversation to a human operator.

Core version: acknowledges the handoff. Persistent tickets, pausing and
resuming with the operator's reply come in T17.
"""

from app.state import GraphState

FORWARDED = "I'm forwarding your request to a human agent, who will reply in this conversation."
UNVERIFIED = (
    "I could not confirm this in Getnet's official sources, so I'm forwarding your question "
    "to a human agent, who will reply in this conversation."
)


def escalate(state: GraphState, deps) -> dict:
    # One final message: the escalation replaces any unverified draft.
    text = UNVERIFIED if state.get("escalate_reason") == "unverified_answer" else FORWARDED
    return {"drafts": [text], "route": [*state.get("route", []), "escalation"]}
