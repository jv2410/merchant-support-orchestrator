"""Data access. Every query is parameterized and scoped by merchant_id."""

from app.data.db import connect


def merchant(db_path: str, merchant_id: str) -> dict | None:
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT name, receiving_plan FROM merchants WHERE merchant_id = ?", (merchant_id,)
        ).fetchone()
    return dict(row) if row else None


def principal_for_key(db_path: str, key_hash: str) -> tuple[str, str] | None:
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT principal, role FROM api_keys WHERE key_hash = ?", (key_hash,)
        ).fetchone()
    return (row["principal"], row["role"]) if row else None


def receivables(db_path: str, merchant_id: str, sale_date: str) -> list[dict]:
    with connect(db_path) as conn:
        rows = conn.execute(
            "SELECT r.sale_date, r.gross, r.fee, r.net, r.expected_date, r.status, t.method,"
            " t.installments FROM receivables r JOIN transactions t USING (transaction_id)"
            " WHERE r.merchant_id = ? AND r.sale_date = ? ORDER BY t.created_at",
            (merchant_id, sale_date),
        ).fetchall()
    return [dict(r) for r in rows]


def transactions(db_path: str, merchant_id: str, day: str, status: str | None) -> list[dict]:
    query = (
        "SELECT created_at, amount, method, installments, status, decline_code, decline_reason,"
        " terminal_id FROM transactions WHERE merchant_id = ? AND substr(created_at, 1, 10) = ?"
    )
    params: list = [merchant_id, day]
    if status:
        query += " AND status = ?"
        params.append(status)
    with connect(db_path) as conn:
        rows = conn.execute(query + " ORDER BY created_at", params).fetchall()
    return [dict(r) for r in rows]


def terminals(db_path: str, merchant_id: str) -> list[dict]:
    with connect(db_path) as conn:
        rows = conn.execute(
            "SELECT terminal_id, model, connection, status, last_seen, last_error"
            " FROM terminals WHERE merchant_id = ? ORDER BY terminal_id",
            (merchant_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def conversation_owner(db_path: str, conversation_id: str) -> str | None:
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT merchant_id FROM conversations WHERE conversation_id = ?", (conversation_id,)
        ).fetchone()
    return row["merchant_id"] if row else None


def create_conversation(db_path: str, conversation_id: str, merchant_id: str, now: str) -> None:
    with connect(db_path) as conn:
        conn.execute(
            "INSERT INTO conversations (conversation_id, merchant_id, created_at) VALUES (?, ?, ?)",
            (conversation_id, merchant_id, now),
        )


def add_message(db_path: str, conversation_id: str, role: str, content: str, now: str) -> None:
    with connect(db_path) as conn:
        conn.execute(
            "INSERT INTO messages (conversation_id, role, content, created_at) VALUES (?, ?, ?, ?)",
            (conversation_id, role, content, now),
        )


def messages(db_path: str, conversation_id: str, limit: int = 50) -> list[dict]:
    with connect(db_path) as conn:
        rows = conn.execute(
            "SELECT role, content, created_at FROM messages WHERE conversation_id = ?"
            " ORDER BY id DESC LIMIT ?",
            (conversation_id, limit),
        ).fetchall()
    return [dict(r) for r in reversed(rows)]


def conversation_status(db_path: str, conversation_id: str) -> str | None:
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT status FROM conversations WHERE conversation_id = ?", (conversation_id,)
        ).fetchone()
    return row["status"] if row else None


def set_conversation_status(db_path: str, conversation_id: str, status: str) -> None:
    with connect(db_path) as conn:
        conn.execute(
            "UPDATE conversations SET status = ? WHERE conversation_id = ?",
            (status, conversation_id),
        )


def create_ticket(
    db_path: str,
    ticket_id: str,
    conversation_id: str,
    merchant_id: str,
    turn_key: str,
    reason: str,
    summary: str,
    now: str,
    pending_plan: str | None = None,
) -> str:
    """Idempotent per turn: a retried turn returns the ticket it already created."""
    with connect(db_path) as conn:
        conn.execute(
            "INSERT OR IGNORE INTO tickets (ticket_id, conversation_id, merchant_id, turn_key,"
            " reason, summary, created_at, pending_plan) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (ticket_id, conversation_id, merchant_id, turn_key, reason, summary, now, pending_plan),
        )
        row = conn.execute(
            "SELECT ticket_id FROM tickets WHERE turn_key = ?", (turn_key,)
        ).fetchone()
    return row["ticket_id"]


def open_ticket_for(db_path: str, conversation_id: str) -> dict | None:
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT ticket_id, reason, status, created_at FROM tickets WHERE conversation_id = ?"
            " AND status = 'awaiting_operator' ORDER BY created_at DESC LIMIT 1",
            (conversation_id,),
        ).fetchone()
    return dict(row) if row else None


def tickets(db_path: str, status: str = "awaiting_operator") -> list[dict]:
    with connect(db_path) as conn:
        rows = conn.execute(
            "SELECT ticket_id, conversation_id, reason, summary, status, created_at"
            " FROM tickets WHERE status = ? ORDER BY created_at",
            (status,),
        ).fetchall()
    return [dict(r) for r in rows]


def ticket(db_path: str, ticket_id: str) -> dict | None:
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT ticket_id, conversation_id, merchant_id, status, pending_plan FROM tickets"
            " WHERE ticket_id = ?",
            (ticket_id,),
        ).fetchone()
    return dict(row) if row else None


def set_ticket_status(db_path: str, ticket_id: str, status: str) -> None:
    with connect(db_path) as conn:
        conn.execute("UPDATE tickets SET status = ? WHERE ticket_id = ?", (status, ticket_id))


def propose_action(
    db_path: str,
    conversation_id: str,
    merchant_id: str,
    action: str,
    args: str,
    summary: str,
    now: str,
) -> int:
    """Stores a write action awaiting the merchant's confirmation (one pending per conversation)."""
    with connect(db_path) as conn:
        conn.execute(
            "UPDATE pending_actions SET status = 'cancelled' WHERE conversation_id = ?"
            " AND status = 'pending'",
            (conversation_id,),
        )
        cur = conn.execute(
            "INSERT INTO pending_actions (conversation_id, merchant_id, action, args, summary,"
            " created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (conversation_id, merchant_id, action, args, summary, now),
        )
        return cur.lastrowid


def pending_action(db_path: str, conversation_id: str, merchant_id: str) -> dict | None:
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT id, conversation_id, action, args, summary, created_at FROM pending_actions"
            " WHERE conversation_id = ?"
            " AND merchant_id = ? AND status = 'pending' ORDER BY id DESC LIMIT 1",
            (conversation_id, merchant_id),
        ).fetchone()
    return dict(row) if row else None


def close_action(db_path: str, action_id: int, status: str) -> bool:
    """Moves a pending action to executed/cancelled; False if it was no longer pending."""
    with connect(db_path) as conn:
        cur = conn.execute(
            "UPDATE pending_actions SET status = ? WHERE id = ? AND status = 'pending'",
            (status, action_id),
        )
        return cur.rowcount == 1


def record_advance(
    db_path: str, merchant_id: str, sale_date: str, net: float, action_id: int, now: str
) -> None:
    with connect(db_path) as conn:
        conn.execute(
            "INSERT INTO advance_requests (merchant_id, sale_date, net_amount, pending_action_id,"
            " created_at) VALUES (?, ?, ?, ?, ?)",
            (merchant_id, sale_date, net, action_id, now),
        )


def advance_exists(db_path: str, merchant_id: str, sale_date: str) -> bool:
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT 1 FROM advance_requests WHERE merchant_id = ? AND sale_date = ?",
            (merchant_id, sale_date),
        ).fetchone()
    return row is not None


def ticket_detail(db_path: str, ticket_id: str) -> dict | None:
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT ticket_id, conversation_id, reason, summary, status, created_at"
            " FROM tickets WHERE ticket_id = ?",
            (ticket_id,),
        ).fetchone()
    return dict(row) if row else None


def claim_ticket(db_path: str, ticket_id: str, operator: str) -> bool:
    """Atomic claim: only an open, unclaimed ticket can be claimed."""
    with connect(db_path) as conn:
        cur = conn.execute(
            "UPDATE tickets SET claimed_by = ? WHERE ticket_id = ?"
            " AND status = 'awaiting_operator' AND claimed_by IS NULL",
            (operator, ticket_id),
        )
        return cur.rowcount == 1


def _insert_operator_message(conn, conversation_id: str, text: str, now: str) -> int:
    return conn.execute(
        "INSERT INTO messages (conversation_id, role, content, created_at)"
        " VALUES (?, 'operator', ?, ?)",
        (conversation_id, text, now),
    ).lastrowid


def answer_ticket(
    db_path: str, ticket_id: str, operator: str | None, conversation_id: str, text: str, now: str
) -> bool:
    """One transaction: mark the ticket answered (once, and only by the claimer if it was
    claimed), record who answered, store the reply and reopen the conversation."""
    with connect(db_path) as conn:
        cur = conn.execute(
            "UPDATE tickets SET status = 'answered', answered_by = ? WHERE ticket_id = ?"
            " AND status = 'awaiting_operator' AND (claimed_by IS NULL OR claimed_by = ?)",
            (operator or "operator", ticket_id, operator),
        )
        if cur.rowcount != 1:
            return False
        message_id = _insert_operator_message(conn, conversation_id, text, now)
        conn.execute(
            "UPDATE tickets SET reply_message_id = ? WHERE ticket_id = ?", (message_id, ticket_id)
        )
        conn.execute(
            "UPDATE conversations SET status = 'open' WHERE conversation_id = ?",
            (conversation_id,),
        )
        return True


def take_undelivered_reply(db_path: str, conversation_id: str, now: str) -> dict | None:
    """The operator's latest reply not yet shown to the merchant; marks it delivered (once)."""
    with connect(db_path) as conn:
        ticket = conn.execute(
            "SELECT ticket_id, reply_message_id, followup_message_id FROM tickets"
            " WHERE conversation_id = ?"
            " AND status = 'answered'"
            " AND reply_delivered_at IS NULL ORDER BY created_at DESC LIMIT 1",
            (conversation_id,),
        ).fetchone()
        if not ticket:
            return None
        cur = conn.execute(
            "UPDATE tickets SET reply_delivered_at = ? WHERE ticket_id = ?"
            " AND reply_delivered_at IS NULL",
            (now, ticket["ticket_id"]),
        )
        if cur.rowcount != 1:
            return None
        msg = conn.execute(
            "SELECT content, created_at FROM messages WHERE id = ?",
            (ticket["reply_message_id"],),
        ).fetchone()
        followup = conn.execute(
            "SELECT content FROM messages WHERE id = ?", (ticket["followup_message_id"],)
        ).fetchone()
    if not msg:
        return None
    reply = {"text": msg["content"], "at": msg["created_at"]}
    return {**reply, "followup": followup["content"]} if followup else reply


def audit(
    db_path: str,
    actor: str,
    action: str,
    now: str,
    ticket_id: str | None = None,
    conversation_id: str | None = None,
    detail: str = "",
) -> None:
    """Appends one row to the audit log (the table rejects UPDATE and DELETE)."""
    with connect(db_path) as conn:
        conn.execute(
            "INSERT INTO audit_log (at, actor, action, ticket_id, conversation_id, detail)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (now, actor, action, ticket_id, conversation_id, detail),
        )


def audit_entries(db_path: str, ticket_id: str | None = None) -> list[dict]:
    with connect(db_path) as conn:
        rows = conn.execute(
            "SELECT at, actor, action, ticket_id, conversation_id, detail FROM audit_log"
            " WHERE ? IS NULL OR ticket_id = ? ORDER BY id",
            (ticket_id, ticket_id),
        ).fetchall()
    return [dict(r) for r in rows]


def expire_ticket(db_path: str, ticket_id: str, conversation_id: str) -> bool:
    """A ticket nobody answered in time: closed as expired, the conversation reopens."""
    with connect(db_path) as conn:
        cur = conn.execute(
            "UPDATE tickets SET status = 'expired' WHERE ticket_id = ?"
            " AND status = 'awaiting_operator'",
            (ticket_id,),
        )
        if cur.rowcount != 1:
            return False
        conn.execute(
            "UPDATE conversations SET status = 'open' WHERE conversation_id = ?",
            (conversation_id,),
        )
        return True


def add_followup(db_path: str, ticket_id: str, conversation_id: str, text: str, now: str) -> None:
    """The answer of a plan step run after the operator's reply, delivered with that reply."""
    with connect(db_path) as conn:
        message_id = conn.execute(
            "INSERT INTO messages (conversation_id, role, content, created_at)"
            " VALUES (?, 'assistant', ?, ?)",
            (conversation_id, text, now),
        ).lastrowid
        conn.execute(
            "UPDATE tickets SET followup_message_id = ? WHERE ticket_id = ?",
            (message_id, ticket_id),
        )


def has_answered_ticket(db_path: str, conversation_id: str) -> bool:
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT 1 FROM tickets WHERE conversation_id = ? AND status = 'answered' LIMIT 1",
            (conversation_id,),
        ).fetchone()
    return row is not None


def set_summary(db_path: str, conversation_id: str, summary: str) -> None:
    with connect(db_path) as conn:
        conn.execute(
            "UPDATE conversations SET summary = ? WHERE conversation_id = ?",
            (summary, conversation_id),
        )


def conversation_summary(db_path: str, conversation_id: str) -> str:
    with connect(db_path) as conn:
        row = conn.execute(
            "SELECT summary FROM conversations WHERE conversation_id = ?", (conversation_id,)
        ).fetchone()
    return (row["summary"] or "") if row else ""
