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
