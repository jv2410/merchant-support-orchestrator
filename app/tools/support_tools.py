"""Customer Support tools.

The schemas sent to the model have no identity parameter: `run_tool` receives
the authenticated merchant from the graph state and drops any argument the
tool does not declare (an injected `user_id`, `merchantId`, ...).
"""

import logging
import os
import re
from datetime import date, timedelta

from app import clock
from app.data import repository

log = logging.getLogger("app.tools")

SUPPORT_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_receivables",
            "description": "Amounts to be deposited for the merchant's sales of a given day: "
            "gross, fee, net, expected deposit date and whether it is already paid. "
            "Use for questions like 'when will my money be deposited'.",
            "parameters": {
                "type": "object",
                "properties": {
                    "sale_date": {
                        "type": "string",
                        "description": "Day of the sales: 'yesterday', 'today' or YYYY-MM-DD. "
                        "Defaults to yesterday.",
                    }
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_transactions",
            "description": "The merchant's card and Pix transactions of a given day, with status "
            "and, for declined ones, the Getnet error code (e.g. 'ADQ 1-50') and reason. "
            "Use for declined sales and transaction errors.",
            "parameters": {
                "type": "object",
                "properties": {
                    "date": {
                        "type": "string",
                        "description": "'yesterday', 'today' or YYYY-MM-DD. Defaults to yesterday.",
                    },
                    "status": {
                        "type": "string",
                        "enum": ["approved", "declined"],
                        "description": "Filter by status. Omit for all.",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "request_receivables_advance",
            "description": "Proposes advancing the merchant's scheduled card receivables of a "
            "sale day. It does NOT execute: it returns the amount and asks the merchant to "
            "confirm in their next message; only an explicit confirmation executes it.",
            "parameters": {
                "type": "object",
                "properties": {
                    "sale_date": {
                        "type": "string",
                        "description": "'yesterday', 'today' or YYYY-MM-DD. Defaults to yesterday.",
                    }
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_terminal_status",
            "description": "The merchant's card machines: model, connection type (wifi/4G), "
            "online/offline status, last time seen and last error code. Use for machines "
            "that are offline or cannot connect, not for declined transactions.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]

_DECLARED = {
    t["function"]["name"]: set(t["function"]["parameters"]["properties"]) for t in SUPPORT_TOOLS
}
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _resolve_day(value: str | None, today: date) -> str | None:
    """'yesterday'/'today'/YYYY-MM-DD → ISO date; anything else → None (invalid)."""
    value = (value or "yesterday").strip().lower()
    if value in ("yesterday", "ontem"):
        return (today - timedelta(days=1)).isoformat()
    if value in ("today", "hoje"):
        return today.isoformat()
    return value if _ISO_DATE.match(value) else None


def _brl(value: float) -> str:
    return "R$ " + f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def run_tool(
    name: str,
    args: dict,
    *,
    merchant_id: str,
    db_path: str,
    today: date | None = None,
    conversation_id: str | None = None,
) -> dict:
    """Runs a support tool for the authenticated merchant. Never raises to the model."""
    if name not in _DECLARED:
        return {"error": f"unknown tool '{name}'"}
    today = today or clock.today()
    ignored = sorted(set(args) - _DECLARED[name])
    if ignored:
        log.warning(
            "security_event",
            extra={"event": "undeclared_tool_args", "tool": name, "tool_args": ignored},
        )
    args = {k: v for k, v in args.items() if k in _DECLARED[name]}

    if name == "request_receivables_advance":
        return _propose_advance(args, merchant_id, db_path, today, conversation_id, ignored)
    if name == "get_terminal_status":
        result: dict = {"terminals": repository.terminals(db_path, merchant_id)}
    elif name == "get_receivables":
        day = _resolve_day(args.get("sale_date"), today)
        if not day:
            return {"error": "sale_date must be 'yesterday', 'today' or YYYY-MM-DD"}
        rows = repository.receivables(db_path, merchant_id, day)
        for r in rows:
            r["net_brl"] = _brl(r["net"])
        result = {
            "sale_date": day,
            "receivables": rows,
            "total_net_brl": _brl(sum(r["net"] for r in rows)),
        }
    else:  # get_transactions
        day = _resolve_day(args.get("date"), today)
        status = args.get("status")
        if not day or status not in (None, "approved", "declined"):
            return {
                "error": "date must be 'yesterday', 'today' or YYYY-MM-DD; status "
                "'approved' or 'declined'"
            }
        rows = repository.transactions(db_path, merchant_id, day, status)
        for r in rows:
            r["amount_brl"] = _brl(r["amount"])
        result = {"date": day, "transactions": rows}

    if ignored:
        result["note"] = "Identity is taken from the authenticated session; ignored: " + ", ".join(
            ignored
        )
    return result


def _advanceable(db_path: str, merchant_id: str, day: str) -> tuple[float, float]:
    """Net and gross of the card receivables of a sale day that are still scheduled."""
    rows = [
        r
        for r in repository.receivables(db_path, merchant_id, day)
        if r["status"] == "scheduled" and r["method"] != "pix"
    ]
    return round(sum(r["net"] for r in rows), 2), round(sum(r["gross"] for r in rows), 2)


def _propose_advance(args, merchant_id, db_path, today, conversation_id, ignored) -> dict:
    """Write action, step 1: compute what would be advanced and store it as pending."""
    import json
    from datetime import UTC, datetime

    day = _resolve_day(args.get("sale_date"), today)
    if not day:
        return {"error": "sale_date must be 'yesterday', 'today' or YYYY-MM-DD"}
    if not conversation_id:
        return {"error": "advance requests need a conversation"}
    if repository.advance_exists(db_path, merchant_id, day):
        # Business idempotency: the same sale day is never advanced twice.
        return {"status": "already_advanced", "sale_date": day}
    net, gross = _advanceable(db_path, merchant_id, day)
    if not net:
        return {"status": "nothing_to_advance", "sale_date": day}
    summary = (
        f"Advance {_brl(net)} of card sales from {day} (scheduled receivables; gross "
        f"{_brl(gross)} minus the sale fees already applied). The advance fee is set by your "
        "contract and is deducted from this amount; it is not calculated here."
    )
    repository.propose_action(
        db_path,
        conversation_id,
        merchant_id,
        "request_receivables_advance",
        json.dumps({"sale_date": day, "net": net}),
        summary,
        datetime.now(UTC).isoformat(timespec="seconds"),
    )
    result = {
        "status": "confirmation_required",
        "summary": summary,
        "next_step": "Ask the merchant to reply 'yes' to confirm or 'no' to cancel.",
    }
    if ignored:
        result["note"] = "Identity is taken from the authenticated session."
    return result


# Explicit confirmations only: the whole message must be one of these phrases. A question
# ("sim, mas qual a taxa?") or a condition ("sim, mas só amanhã") is never a confirmation.
CONFIRM_PHRASES = {
    "sim",
    "yes",
    "confirmo",
    "confirm",
    "confirmar",
    "sim confirmo",
    "yes confirm",
    "yes i confirm",
    "sim eu confirmo",
    "sim pode",
    "pode confirmar",
    "sim por favor",
    "yes please",
    "ok confirmo",
    "confirmado",
    "confirmed",
}
DENY_WORDS = {"nao", "no", "cancela", "cancelar", "cancel"}


def confirmation_of(message: str) -> str | None:
    """'confirm', 'deny' or None. Confirmation is strict (a whole explicit phrase, no question);
    any deny word cancels, which is the safe direction."""
    from app.agents.guard import normalize

    text = normalize(message)
    words = re.sub(r"[^\w\s]", " ", text).split()
    if set(words) & DENY_WORDS:
        return "deny"
    if "?" not in text and " ".join(words) in CONFIRM_PHRASES:
        return "confirm"
    return None


def execute_pending(db_path: str, action: dict, merchant_id: str) -> str:
    """Write action, step 2 (only after explicit confirmation): executes once."""
    import json
    from datetime import UTC, datetime

    args = json.loads(action["args"])
    day = args["sale_date"]
    if repository.advance_exists(db_path, merchant_id, day):
        repository.close_action(db_path, action["id"], "cancelled")
        return f"The sales from {day} were already advanced; nothing was done."
    # The merchant confirmed what they were shown: an old proposal, or an amount that changed
    # since (a receivable was paid in the meantime), is not executed.
    ttl = float(os.getenv("PENDING_ACTION_TTL_MINUTES", "10"))
    age = datetime.now(UTC) - datetime.fromisoformat(action["created_at"])
    expired = age.total_seconds() > ttl * 60
    net, _ = _advanceable(db_path, merchant_id, day)
    if expired or net != args["net"]:
        repository.close_action(db_path, action["id"], "cancelled")
        why = "That proposal expired" if expired else "The amount available changed"
        if not net:
            return (
                f"{why}; nothing was done. The card receivables from {day} are no longer "
                "available to advance (already paid)."
            )
        _propose_advance(
            {"sale_date": day}, merchant_id, db_path, None, action.get("conversation_id"), []
        )
        return (
            f"{why}; nothing was done. Now {_brl(net)} of card sales from {day} can be advanced. "
            "Reply 'yes' to confirm or 'no' to cancel."
        )
    if not repository.close_action(db_path, action["id"], "executed"):
        return "That request was already handled."
    repository.record_advance(
        db_path,
        merchant_id,
        args["sale_date"],
        args["net"],
        action["id"],
        datetime.now(UTC).isoformat(timespec="seconds"),
    )
    log.info("write_action_executed", extra={"action": action["action"], "action_id": action["id"]})
    repository.audit(
        db_path,
        actor=merchant_id,
        action="write_executed",
        now=datetime.now(UTC).isoformat(timespec="seconds"),
        conversation_id=action.get("conversation_id"),
        detail=f"{action['action']} #{action['id']} sale_date={args['sale_date']}",
    )
    return (
        f"Done: the advance of {_brl(args['net'])} of card sales from {args['sale_date']} "
        "was requested. The fee and the credit date follow your contract."
    )
