"""Customer Support tools.

The schemas sent to the model have no identity parameter: `run_tool` receives
the authenticated merchant from the graph state and drops any argument the
tool does not declare (an injected `user_id`, `merchantId`, ...).
"""

import logging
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
    name: str, args: dict, *, merchant_id: str, db_path: str, today: date | None = None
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
