"""Write action behind explicit confirmation in the next turn (request a receivables advance)."""

import sqlite3

import pytest
from fastapi.testclient import TestClient

from app.llm.base import LLMResponse, ToolCall
from app.llm.fake import FakeLLM
from app.main import create_app
from app.state import RouterDecision
from tests.stubs import StubRetriever

KEY = {"X-API-Key": "demo-key-cliente1988"}


def account():
    return RouterDecision(intents=["account"], confidence=0.9, plan=["support"])


def ask_for_advance(llm):
    llm.add("router", account())
    llm.add(
        "support",
        LLMResponse(
            tool_calls=[ToolCall("c1", "request_receivables_advance", {"sale_date": "yesterday"})]
        ),
        "I can request the advance of R$ 461,33. Reply 'yes' to confirm.",
    )


def setup(db_path):
    llm = FakeLLM()
    client = TestClient(create_app(llm=llm, db_path=db_path, retriever=StubRetriever([])))
    return llm, client


def chat(client, message, cid=None):
    return client.post(
        "/chat",
        headers=KEY,
        json={"message": message, "user_id": "cliente1988", "conversation_id": cid},
    ).json()


def advances(db_path):
    with sqlite3.connect(db_path) as conn:
        return conn.execute("select count(*) from advance_requests").fetchone()[0]


@pytest.mark.owasp_llm06
def test_tool_call_only_proposes_and_confirmation_executes_once(db_path):
    llm, client = setup(db_path)
    ask_for_advance(llm)
    first = chat(client, "Can I advance yesterday's sales?")
    assert first["pending_action"]["action"] == "request_receivables_advance"
    assert advances(db_path) == 0  # nothing executed on the model's call

    done = chat(client, "Sim, confirmo", first["conversation_id"])
    assert done["route"] == ["confirmed_action"] and "R$" in done["answer"]
    assert advances(db_path) == 1
    assert [c["agent"] for c in llm.calls] == ["router", "support", "support"]  # no LLM on confirm

    again = chat(client, "yes", first["conversation_id"])  # nothing pending any more
    assert again["route"] != ["confirmed_action"] or advances(db_path) == 1
    assert advances(db_path) == 1


@pytest.mark.owasp_llm06
def test_no_or_any_other_message_cancels_the_pending_action(db_path):
    llm, client = setup(db_path)
    ask_for_advance(llm)
    cid = chat(client, "Can I advance yesterday's sales?")["conversation_id"]
    cancelled = chat(client, "não, deixa", cid)
    assert cancelled["route"] == ["cancelled_action"] and advances(db_path) == 0

    ask_for_advance(llm)
    cid = chat(client, "Can I advance yesterday's sales?")["conversation_id"]
    llm.add("router", RouterDecision(intents=["out_of_scope"], confidence=0.9, plan=["knowledge"]))
    chat(client, "Write me a poem", cid)  # not a confirmation: the proposal expires
    llm.add("router", RouterDecision(intents=["out_of_scope"], confidence=0.9, plan=["knowledge"]))
    late = chat(client, "yes", cid)
    assert late["route"] != ["confirmed_action"] and advances(db_path) == 0


@pytest.mark.owasp_llm06
def test_the_write_tool_has_no_identity_or_amount_parameter():
    from app.tools.support_tools import SUPPORT_TOOLS

    tool = next(t for t in SUPPORT_TOOLS if t["function"]["name"] == "request_receivables_advance")
    assert set(tool["function"]["parameters"]["properties"]) == {"sale_date"}


@pytest.mark.owasp_llm06
def test_only_explicit_words_confirm():
    from app.tools.support_tools import confirmation_of

    assert confirmation_of("Sim, confirmo.") == "confirm"
    assert confirmation_of("yes") == "confirm"
    assert confirmation_of("Não, cancela") == "deny"
    for vague in (
        "ok, e quando cai?",
        "pode ser depois",
        "hmm",
        "quanto custa a taxa?",
        "sim, mas qual a taxa antes?",
        "yes but what is the fee",
    ):
        assert confirmation_of(vague) is None, vague


@pytest.mark.owasp_llm06
def test_proposal_shows_the_fee_and_the_same_day_cannot_be_advanced_twice(db_path):
    llm, client = setup(db_path)
    ask_for_advance(llm)
    first = chat(client, "Can I advance yesterday's sales?")
    assert "fee" in first["pending_action"]["summary"].lower()
    assert "R$" in first["pending_action"]["summary"]
    chat(client, "sim", first["conversation_id"])
    assert advances(db_path) == 1

    from app.tools.support_tools import run_tool

    again = run_tool(
        "request_receivables_advance",
        {"sale_date": "yesterday"},
        merchant_id="cliente1988",
        db_path=db_path,
        conversation_id="other",
    )
    assert again["status"] == "already_advanced" and advances(db_path) == 1


@pytest.mark.owasp_llm02
def test_confirmation_message_is_stored_masked(db_path):
    llm, client = setup(db_path)
    ask_for_advance(llm)
    cid = chat(client, "Can I advance yesterday's sales?")["conversation_id"]
    chat(client, "não, meu CPF é 529.982.247-25", cid)
    history = client.get(f"/conversations/{cid}", headers=KEY).json()["messages"]
    assert not any("529.982.247-25" in m["content"] for m in history)


def test_executed_write_is_in_the_audit_log(db_path):
    from app.data import repository

    llm, client = setup(db_path)
    ask_for_advance(llm)
    first = chat(client, "Can I advance yesterday's sales?")
    chat(client, "Sim, confirmo", first["conversation_id"])
    rows = [r for r in repository.audit_entries(db_path) if r["action"] == "write_executed"]
    assert len(rows) == 1 and rows[0]["actor"] == "cliente1988"
    assert rows[0]["conversation_id"] == first["conversation_id"]
    assert "request_receivables_advance" in rows[0]["detail"]


def _proposal(llm, client):
    ask_for_advance(llm)
    return chat(client, "Can I advance yesterday's sales?")["conversation_id"]


def _sql(db_path, statement):
    with sqlite3.connect(db_path) as conn:
        conn.execute(statement)


def test_an_expired_proposal_is_not_executed_and_a_new_one_is_offered(db_path):
    llm, client = setup(db_path)
    cid = _proposal(llm, client)
    _sql(db_path, "UPDATE pending_actions SET created_at = '2020-01-01T00:00:00+00:00'")
    reply = chat(client, "Sim, confirmo", cid)
    assert advances(db_path) == 0
    assert reply["answer"].startswith("That proposal expired; nothing was done.")
    assert "R$ 461,33" in reply["answer"]  # the current amount, proposed again
    assert chat(client, "Sim, confirmo", cid)["route"] == ["confirmed_action"]
    assert advances(db_path) == 1


def test_a_changed_amount_is_not_executed(db_path):
    llm, client = setup(db_path)
    cid = _proposal(llm, client)
    # one of yesterday's card receivables was paid in the meantime
    _sql(
        db_path,
        "UPDATE receivables SET status = 'paid' WHERE merchant_id = 'cliente1988' AND net = 116.22",
    )
    reply = chat(client, "yes", cid)
    assert advances(db_path) == 0
    assert reply["answer"].startswith("The amount available changed; nothing was done.")
    assert "R$ 345,11" in reply["answer"]


def test_receivables_already_paid_are_not_advanced(db_path):
    llm, client = setup(db_path)
    cid = _proposal(llm, client)
    _sql(db_path, "UPDATE receivables SET status = 'paid' WHERE merchant_id = 'cliente1988'")
    reply = chat(client, "yes", cid)
    assert advances(db_path) == 0
    assert "no longer available to advance" in reply["answer"]
