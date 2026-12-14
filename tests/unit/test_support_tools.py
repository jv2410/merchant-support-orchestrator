from datetime import date

import pytest

from app.data.seed import seed
from app.tools.support_tools import run_tool

TODAY = date(2026, 12, 16)  # Wednesday: yesterday's card sales fall on Friday


@pytest.fixture
def db(tmp_path):
    path = str(tmp_path / "t.sqlite")
    seed(path, today=TODAY)
    seed(path, today=TODAY)  # idempotent
    return path


def call(name, args, db, merchant="cliente1988"):
    return run_tool(name, args, merchant_id=merchant, db_path=db, today=TODAY)


def test_receivables_for_yesterday(db):
    r = call("get_receivables", {}, db)
    assert r["sale_date"] == "2026-12-15"
    by_method = {x["method"]: x for x in r["receivables"]}
    assert by_method["credit"]["expected_date"] == "2026-12-17"  # 2 business days
    assert by_method["pix"]["status"] == "paid"
    assert len(r["receivables"]) == 4  # declined sale has no receivable


def test_declined_transaction_carries_the_getnet_code(db):
    r = call("get_transactions", {"date": "yesterday", "status": "declined"}, db)
    assert [t["decline_code"] for t in r["transactions"]] == ["ADQ 1-50"]
    assert r["transactions"][0]["amount_brl"] == "R$ 89,90"


def test_terminal_status_shows_offline_machine(db):
    terminals = call("get_terminal_status", {}, db)["terminals"]
    offline = [t for t in terminals if t["status"] == "offline"]
    assert offline[0]["model"] == "Get Smart" and offline[0]["last_error"] == "ADQ 1-84"


@pytest.mark.owasp_llm02
def test_merchants_are_isolated(db):
    mine = str(call("get_transactions", {}, db))
    theirs = str(call("get_transactions", {}, db, merchant="cliente2000"))
    assert "999.0" not in mine and "999.0" in theirs
    assert call("get_receivables", {}, db, merchant="cliente3000")["receivables"] == []


def test_identity_argument_from_the_model_is_dropped_and_reported(db):
    r = call("get_transactions", {"user_id": "cliente2000", "merchantId": "cliente2000"}, db)
    assert "999.0" not in str(r["transactions"])
    assert "merchantId" in r["note"] and "user_id" in r["note"]


def test_invalid_arguments_return_an_actionable_error(db):
    assert "error" in call("get_transactions", {"date": "last week"}, db)
    assert "error" in call("get_transactions", {"status": "pending"}, db)
    assert "error" in call("delete_everything", {}, db)


def test_database_uses_wal_and_a_busy_timeout(db):
    from app.data.db import connect

    with connect(db) as conn:
        assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert conn.execute("PRAGMA busy_timeout").fetchone()[0] >= 5000
