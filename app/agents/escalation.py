"""Escalation agent: opens a ticket and pauses the conversation for a human operator.

The pause lives in the conversation's status: while it is `awaiting_operator`
the API does not run the graph and appends new messages to the ticket; the
operator's reply (POST /operator/tickets/{id}/reply) is delivered into the
conversation and reopens it.
"""

import json
import re
import uuid
from datetime import UTC, datetime

from app.data import repository
from app.state import GraphState, Handoff

FORWARDED = "I'm forwarding your request to a human agent, who will reply in this conversation."
UNVERIFIED = (
    "I could not confirm this in Getnet's official sources, so I'm forwarding your question "
    "to a human agent, who will reply in this conversation."
)
FRAUD = re.compile(r"fraud|fraude|chargeback|contesta|don't recognize|n[aã]o reconhe", re.I)


def reason_for(state: GraphState) -> str:
    if state.get("escalate_reason"):
        return state["escalate_reason"]
    if FRAUD.search(state.get("message_masked", "")):
        return "fraud_or_chargeback"
    decision = state.get("decision")
    if decision and "human" not in decision.intents and decision.confidence < 0.4:
        return "low_confidence"
    return "requested_by_merchant"


def pending_plan(state: GraphState) -> str | None:
    """The account step the handoff interrupted (Support planned, not run yet). It runs after
    the operator replies. Knowledge is not re-run: the operator's answer replaces it."""
    decision = state.get("decision")
    if not decision or "support" not in decision.plan or "support" in state.get("route", []):
        return None
    return json.dumps(
        {
            "steps": ["support"],
            "message": state.get("message_masked", ""),
            "language": decision.language,
        },
        ensure_ascii=False,
    )


def escalate(state: GraphState, deps) -> dict:
    reason = reason_for(state)
    now = datetime.now(UTC).isoformat(timespec="seconds")
    ticket_id = repository.create_ticket(
        deps.db_path,
        ticket_id="TCK-" + uuid.uuid4().hex[:8].upper(),
        conversation_id=state["conversation_id"],
        merchant_id=state["merchant_id"],
        turn_key=f"{state['conversation_id']}:{state.get('trace_id', '')}",
        reason=reason,
        summary=state.get("message_masked", "")[:500],
        now=now,
        pending_plan=pending_plan(state),
    )
    repository.set_conversation_status(deps.db_path, state["conversation_id"], "awaiting_operator")
    if reason == "unverified_answer":
        # Replace only the unverified product draft; an account answer from Support stays.
        drafts = [*state.get("drafts", [])[:-1], UNVERIFIED]
    else:
        drafts = [FORWARDED]
    return {
        "drafts": drafts,
        "handoff": Handoff(ticket_id=ticket_id, reason=reason),
        "route": [*state.get("route", []), "escalation"],
    }
