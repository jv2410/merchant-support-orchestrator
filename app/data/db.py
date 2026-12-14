"""SQLite schema and connection helper."""

import sqlite3
from contextlib import contextmanager

SCHEMA = """
CREATE TABLE IF NOT EXISTS merchants (
    merchant_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    receiving_plan TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS api_keys (
    key_hash TEXT PRIMARY KEY,
    principal TEXT NOT NULL,          -- merchant_id, or 'operator'
    role TEXT NOT NULL CHECK (role IN ('merchant', 'operator'))
);
CREATE TABLE IF NOT EXISTS terminals (
    terminal_id TEXT PRIMARY KEY,
    merchant_id TEXT NOT NULL REFERENCES merchants(merchant_id),
    model TEXT NOT NULL,
    connection TEXT NOT NULL,
    status TEXT NOT NULL,
    last_seen TEXT NOT NULL,
    last_error TEXT
);
CREATE TABLE IF NOT EXISTS transactions (
    transaction_id TEXT PRIMARY KEY,
    merchant_id TEXT NOT NULL REFERENCES merchants(merchant_id),
    terminal_id TEXT,
    created_at TEXT NOT NULL,
    amount REAL NOT NULL,
    method TEXT NOT NULL,
    installments INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL CHECK (status IN ('approved', 'declined')),
    decline_code TEXT,
    decline_reason TEXT
);
CREATE TABLE IF NOT EXISTS receivables (
    receivable_id TEXT PRIMARY KEY,
    merchant_id TEXT NOT NULL REFERENCES merchants(merchant_id),
    transaction_id TEXT NOT NULL REFERENCES transactions(transaction_id),
    sale_date TEXT NOT NULL,
    gross REAL NOT NULL,
    fee REAL NOT NULL,
    net REAL NOT NULL,
    expected_date TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('scheduled', 'paid'))
);
CREATE TABLE IF NOT EXISTS conversations (
    conversation_id TEXT PRIMARY KEY,
    merchant_id TEXT NOT NULL REFERENCES merchants(merchant_id),
    status TEXT NOT NULL DEFAULT 'open',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL REFERENCES conversations(conversation_id),
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tickets (
    ticket_id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations(conversation_id),
    merchant_id TEXT NOT NULL,
    turn_key TEXT NOT NULL UNIQUE,
    reason TEXT NOT NULL,
    summary TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'awaiting_operator',
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pending_actions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL,
    merchant_id TEXT NOT NULL,
    action TEXT NOT NULL,
    args TEXT NOT NULL,
    summary TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'executed', 'cancelled')),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    at TEXT NOT NULL,
    actor TEXT NOT NULL,              -- authenticated principal (operator key, merchant or system)
    action TEXT NOT NULL,             -- claim, reply, write_executed, ticket_expired, ...
    ticket_id TEXT,
    conversation_id TEXT,
    detail TEXT NOT NULL DEFAULT ''
);
CREATE TRIGGER IF NOT EXISTS audit_log_no_update BEFORE UPDATE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_log_no_delete BEFORE DELETE ON audit_log
BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
CREATE TABLE IF NOT EXISTS advance_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    merchant_id TEXT NOT NULL,
    sale_date TEXT NOT NULL,
    net_amount REAL NOT NULL,
    pending_action_id INTEGER NOT NULL UNIQUE REFERENCES pending_actions(id),
    created_at TEXT NOT NULL
);
"""


@contextmanager
def connect(db_path: str):
    conn = sqlite3.connect(db_path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")  # wait for a concurrent writer instead of failing
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db(db_path: str) -> None:
    with connect(db_path) as conn:
        conn.execute("PRAGMA journal_mode = WAL")  # readers do not block the writer
        conn.executescript(SCHEMA)
        _add_column(conn, "tickets", "claimed_by", "TEXT")
        _add_column(conn, "tickets", "reply_delivered_at", "TEXT")
        _add_column(conn, "tickets", "answered_by", "TEXT")
        _add_column(conn, "tickets", "reply_message_id", "INTEGER")
        _add_column(conn, "tickets", "pending_plan", "TEXT")  # JSON: steps the handoff interrupted
        _add_column(conn, "tickets", "followup_message_id", "INTEGER")
        _add_column(conn, "conversations", "summary", "TEXT")  # older exchanges, masked


def _add_column(conn, table: str, column: str, decl: str) -> None:
    """Additive, idempotent migration: adds a column only if it is missing."""
    columns = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
    if column not in columns:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
