"""AC-H1/AC-H2: ticket, pause, operator reply, resume."""

from fastapi.testclient import TestClient

from app.llm.fake import FakeLLM
from app.main import create_app
from app.state import RouterDecision
from tests.stubs import StubRetriever

MERCHANT = {"X-API-Key": "demo-key-cliente1988"}
OPERATOR = {"X-API-Key": "demo-key-operator"}


def test_handoff_pauses_and_operator_reply_resumes_the_conversation(db_path):
    llm = FakeLLM(
        {
            "router": [
                RouterDecision(intents=["human"], confidence=0.9, plan=["escalation"]),
                RouterDecision(intents=["out_of_scope"], confidence=0.9, plan=["knowledge"]),
            ]
        }
    )
    client = TestClient(create_app(llm=llm, db_path=db_path, retriever=StubRetriever([])))

    first = client.post(
        "/chat",
        headers=MERCHANT,
        json={
            "message": "Fui cobrado por uma venda que não fiz, acho que é fraude.",
            "user_id": "cliente1988",
        },
    ).json()
    handoff, cid = first["handoff"], first["conversation_id"]
    assert handoff["status"] == "awaiting_operator" and handoff["reason"] == "fraud_or_chargeback"

    # While paused, no agent runs and the message joins the ticket.
    paused = client.post(
        "/chat",
        headers=MERCHANT,
        json={
            "message": "Alguém pode me ajudar?",
            "user_id": "cliente1988",
            "conversation_id": cid,
        },
    ).json()
    assert paused["route"] == ["handoff_pending"]
    assert paused["handoff"]["ticket_id"] == handoff["ticket_id"]
    assert [c["agent"] for c in llm.calls] == ["router"]

    # Operator-only endpoints.
    assert client.get("/operator/tickets", headers=MERCHANT).status_code == 401
    tickets = client.get("/operator/tickets", headers=OPERATOR).json()["tickets"]
    assert [t["ticket_id"] for t in tickets] == [handoff["ticket_id"]]

    r = client.post(
        f"/operator/tickets/{handoff['ticket_id']}/reply",
        headers=OPERATOR,
        json={"message": "Abrimos a contestação, protocolo 123.", "operator": "ana"},
    )
    assert r.json()["status"] == "answered"

    convo = client.get(f"/conversations/{cid}", headers=MERCHANT).json()
    assert convo["status"] == "open"
    assert convo["messages"][-1] == {
        **convo["messages"][-1],
        "role": "operator",
        "content": "Abrimos a contestação, protocolo 123.",
    }

    resumed = client.post(
        "/chat",
        headers=MERCHANT,
        json={"message": "Write me a poem", "user_id": "cliente1988", "conversation_id": cid},
    ).json()
    assert resumed["route"][0] == "guard"  # agents run again
    assert resumed["mode"] == "full"  # the operator turn in history must not break the LLM call
    last_router = [c for c in llm.calls if c["agent"] == "router"][-1]["messages"]
    operator_turns = [m for m in last_router if "protocolo 123" in m["content"]]
    assert operator_turns == [
        {"role": "assistant", "content": "Operator: Abrimos a contestação, protocolo 123."}
    ]
    assert client.get("/operator/tickets", headers=OPERATOR).json()["tickets"] == []


def test_operator_sees_ticket_detail_with_masked_history(db_path):
    llm = FakeLLM(
        {"router": [RouterDecision(intents=["human"], confidence=0.9, plan=["escalation"])]}
    )
    client = TestClient(create_app(llm=llm, db_path=db_path, retriever=StubRetriever([])))
    first = client.post(
        "/chat",
        headers=MERCHANT,
        json={"message": "Falar com atendente, meu CPF é 529.982.247-25", "user_id": "cliente1988"},
    ).json()
    tid = first["handoff"]["ticket_id"]

    assert client.get(f"/operator/tickets/{tid}", headers=MERCHANT).status_code == 401
    assert client.get("/operator/tickets/TCK-NOPE", headers=OPERATOR).status_code == 404
    detail = client.get(f"/operator/tickets/{tid}", headers=OPERATOR).json()
    assert detail["ticket_id"] == tid and detail["reason"] == "requested_by_merchant"
    assert detail["status"] == "awaiting_operator"
    contents = " ".join(m["content"] for m in detail["messages"])
    assert "[CPF]" in contents and "529.982.247-25" not in contents


def _ticket(client, llm):
    llm.add("router", RouterDecision(intents=["human"], confidence=0.9, plan=["escalation"]))
    first = client.post(
        "/chat", headers=MERCHANT, json={"message": "I want a human", "user_id": "cliente1988"}
    ).json()
    return first["handoff"]["ticket_id"], first["conversation_id"]


def test_claim_is_atomic_and_a_second_claim_gets_409(db_path):
    llm = FakeLLM()
    client = TestClient(create_app(llm=llm, db_path=db_path, retriever=StubRetriever([])))
    tid, _ = _ticket(client, llm)
    ok = client.post(f"/operator/tickets/{tid}/claim", headers=ANA, json={"operator": "ana"})
    assert ok.status_code == 200 and ok.json()["claimed_by"] == "ana"
    again = client.post(f"/operator/tickets/{tid}/claim", headers=BRUNO, json={"operator": "bruno"})
    assert again.status_code == 409
    bad = client.post(
        f"/operator/tickets/{tid}/claim", headers=OPERATOR, json={"operator": "x; drop"}
    )
    assert bad.status_code == 422  # operator id validated
    # Only the operator who claimed it can answer.
    other = client.post(
        f"/operator/tickets/{tid}/reply",
        headers=BRUNO,
        json={"message": "hi", "operator": "bruno"},
    )
    assert other.status_code == 409


def test_two_replies_to_the_same_ticket_one_wins(db_path):
    llm = FakeLLM()
    client = TestClient(create_app(llm=llm, db_path=db_path, retriever=StubRetriever([])))
    tid, cid = _ticket(client, llm)
    first = client.post(
        f"/operator/tickets/{tid}/reply",
        headers=OPERATOR,
        json={"message": "Resolvido.", "operator": "ana"},
    )
    second = client.post(
        f"/operator/tickets/{tid}/reply",
        headers=OPERATOR,
        json={"message": "Resposta duplicada.", "operator": "bia"},
    )
    assert sorted([first.status_code, second.status_code]) == [200, 409]
    messages = client.get(f"/conversations/{cid}", headers=MERCHANT).json()["messages"]
    assert [m["content"] for m in messages if m["role"] == "operator"] == ["Resolvido."]


def test_operator_reply_is_delivered_once_on_the_next_chat(db_path):
    llm = FakeLLM()
    client = TestClient(create_app(llm=llm, db_path=db_path, retriever=StubRetriever([])))
    tid, cid = _ticket(client, llm)
    client.post(
        f"/operator/tickets/{tid}/reply",
        headers=OPERATOR,
        json={"message": "Protocolo 777 aberto.", "operator": "ana"},
    )

    def ask():
        llm.add(
            "router", RouterDecision(intents=["out_of_scope"], confidence=0.9, plan=["knowledge"])
        )
        return client.post(
            "/chat",
            headers=MERCHANT,
            json={"message": "ok", "user_id": "cliente1988", "conversation_id": cid},
        ).json()

    first = ask()
    assert first["operator_reply"]["text"] == "Protocolo 777 aberto."
    assert first["operator_reply"]["at"]
    assert ask()["operator_reply"] is None  # delivered once


def test_reply_records_who_answered_and_is_one_transaction(db_path, monkeypatch):
    import sqlite3

    from app.data import repository

    llm = FakeLLM()
    client = TestClient(create_app(llm=llm, db_path=db_path, retriever=StubRetriever([])))
    tid, cid = _ticket(client, llm)
    ok = client.post(
        f"/operator/tickets/{tid}/reply",
        headers=ANA,
        json={"message": "Feito.", "operator": "ana"},
    )
    assert ok.status_code == 200
    with sqlite3.connect(db_path) as conn:
        assert (
            conn.execute("select answered_by from tickets where ticket_id=?", (tid,)).fetchone()[0]
            == "ana"
        )

    # If writing the message fails, the ticket must not end up answered (single transaction).
    tid2, cid2 = _ticket(client, llm)
    monkeypatch.setattr(
        repository,
        "_insert_operator_message",
        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("disk full")),
    )
    try:
        client.post(
            f"/operator/tickets/{tid2}/reply",
            headers=OPERATOR,
            json={"message": "Feito.", "operator": "ana"},
        )
    except RuntimeError:
        pass
    with sqlite3.connect(db_path) as conn:
        status = conn.execute("select status from tickets where ticket_id=?", (tid2,)).fetchone()
    assert status[0] == "awaiting_operator"


def test_reply_requires_an_operator_id(db_path):
    llm = FakeLLM()
    client = TestClient(create_app(llm=llm, db_path=db_path, retriever=StubRetriever([])))
    tid, _ = _ticket(client, llm)
    r = client.post(f"/operator/tickets/{tid}/reply", headers=OPERATOR, json={"message": "x"})
    assert r.status_code == 422


def test_eight_simultaneous_replies_one_wins(db_path):
    from concurrent.futures import ThreadPoolExecutor

    from app.data import repository

    llm = FakeLLM()
    client = TestClient(create_app(llm=llm, db_path=db_path, retriever=StubRetriever([])))
    tid, cid = _ticket(client, llm)
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(
            pool.map(
                lambda i: repository.answer_ticket(
                    db_path, tid, f"op{i}", cid, f"reply {i}", "now"
                ),
                range(8),
            )
        )
    assert results.count(True) == 1 and results.count(False) == 7
    messages = client.get(f"/conversations/{cid}", headers=MERCHANT).json()["messages"]
    assert len([m for m in messages if m["role"] == "operator"]) == 1


def test_delivered_reply_is_the_one_linked_to_the_ticket(db_path):
    from app.data import repository

    llm = FakeLLM()
    client = TestClient(create_app(llm=llm, db_path=db_path, retriever=StubRetriever([])))
    tid, cid = _ticket(client, llm)
    client.post(
        f"/operator/tickets/{tid}/reply",
        headers=OPERATOR,
        json={"message": "Resposta do ticket.", "operator": "ana"},
    )
    # Another operator message lands later in the conversation (not this ticket's reply).
    repository.add_message(db_path, cid, "operator", "Outra mensagem.", "later")
    got = repository.take_undelivered_reply(db_path, cid, "now")
    assert got["text"] == "Resposta do ticket."


def test_migration_adds_columns_to_an_old_database_without_losing_rows(tmp_path):
    import sqlite3

    from app.data.db import init_db

    path = str(tmp_path / "old.sqlite")
    with sqlite3.connect(path) as conn:
        conn.executescript(
            "CREATE TABLE tickets (ticket_id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL,"
            " merchant_id TEXT NOT NULL, turn_key TEXT NOT NULL UNIQUE, reason TEXT NOT NULL,"
            " summary TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'awaiting_operator',"
            " created_at TEXT NOT NULL);"
            "INSERT INTO tickets VALUES ('T1','c1','m1','k1','r','s','answered','2026-12-01');"
        )
    init_db(path)
    init_db(path)  # idempotent
    with sqlite3.connect(path) as conn:
        columns = {r[1] for r in conn.execute("PRAGMA table_info(tickets)")}
        row = conn.execute("SELECT ticket_id, status FROM tickets").fetchall()
    assert {
        "claimed_by",
        "answered_by",
        "reply_delivered_at",
        "reply_message_id",
        "pending_plan",
        "followup_message_id",
    } <= columns
    assert row == [("T1", "answered")]


ANA = {"X-API-Key": "demo-key-operator-ana"}
BRUNO = {"X-API-Key": "demo-key-operator-bruno"}


def test_each_operator_has_a_key_and_cannot_act_as_another(db_path):
    llm = FakeLLM()
    client = TestClient(create_app(llm=llm, db_path=db_path, retriever=StubRetriever([])))
    tid, _ = _ticket(client, llm)
    assert client.get("/operator/tickets", headers=ANA).status_code == 200
    as_other = client.post(
        f"/operator/tickets/{tid}/claim", headers=ANA, json={"operator": "bruno"}
    )
    assert as_other.status_code == 403
    ok = client.post(f"/operator/tickets/{tid}/claim", headers=ANA, json={"operator": "ana"})
    assert ok.json()["claimed_by"] == "ana"
    taken = client.post(
        f"/operator/tickets/{tid}/reply", headers=BRUNO, json={"message": "x", "operator": "bruno"}
    )
    assert taken.status_code == 409  # claimed by ana


def test_audit_log_records_claim_and_reply_and_is_append_only(db_path):
    import sqlite3

    import pytest

    from app.data import repository

    llm = FakeLLM()
    client = TestClient(create_app(llm=llm, db_path=db_path, retriever=StubRetriever([])))
    tid, cid = _ticket(client, llm)
    client.post(f"/operator/tickets/{tid}/claim", headers=ANA, json={"operator": "ana"})
    client.post(
        f"/operator/tickets/{tid}/reply", headers=ANA, json={"message": "Feito.", "operator": "ana"}
    )
    rows = repository.audit_entries(db_path, tid)
    assert [(r["actor"], r["action"], r["detail"]) for r in rows] == [
        ("operator-ana", "claim", "ana"),
        ("operator-ana", "reply", "ana"),
    ]
    assert all(r["conversation_id"] == cid for r in rows)
    with sqlite3.connect(db_path) as conn:
        for sql in ("UPDATE audit_log SET actor = 'x'", "DELETE FROM audit_log"):
            with pytest.raises(sqlite3.DatabaseError, match="append-only"):
                conn.execute(sql)


def test_operator_keys_are_added_to_a_database_seeded_before_they_existed(tmp_path):
    import sqlite3

    from app.data.seed import hash_key, seed

    db = str(tmp_path / "old.sqlite")
    seed(db)
    with sqlite3.connect(db) as conn:
        conn.execute("DELETE FROM api_keys WHERE principal LIKE 'operator-%'")  # an older seed
    seed(db)
    with sqlite3.connect(db) as conn:
        found = conn.execute(
            "SELECT role FROM api_keys WHERE key_hash = ?", (hash_key("demo-key-operator-ana"),)
        ).fetchone()
    assert found == ("operator",)


def test_unanswered_ticket_expires_after_the_ttl_and_the_assistant_answers_again(
    db_path, monkeypatch
):
    import sqlite3

    from app.data import repository

    monkeypatch.setenv("HANDOFF_TTL_HOURS", "2")
    llm = FakeLLM()
    client = TestClient(create_app(llm=llm, db_path=db_path, retriever=StubRetriever([])))
    tid, cid = _ticket(client, llm)
    body = {"message": "Ainda aguardo", "user_id": "cliente1988", "conversation_id": cid}
    assert client.post("/chat", headers=MERCHANT, json=body).json()["route"] == ["handoff_pending"]

    with sqlite3.connect(db_path) as conn:  # the ticket is now 3 hours old
        conn.execute(
            "UPDATE tickets SET created_at = datetime(created_at, '-3 hours') WHERE ticket_id = ?",
            (tid,),
        )
        conn.execute(  # keep the ISO format the API writes
            "UPDATE tickets SET created_at = replace(created_at, ' ', 'T') || '+00:00'"
            " WHERE ticket_id = ?",
            (tid,),
        )
    llm.add("router", RouterDecision(intents=["out_of_scope"], confidence=0.9, plan=["knowledge"]))
    again = client.post("/chat", headers=MERCHANT, json=body).json()
    assert again["route"] != ["handoff_pending"] and "router" in again["route"]
    assert client.get(f"/operator/tickets/{tid}", headers=OPERATOR).json()["status"] == "expired"
    assert [r["action"] for r in repository.audit_entries(db_path, tid)] == ["ticket_expired"]
    late = client.post(
        f"/operator/tickets/{tid}/reply", headers=OPERATOR, json={"message": "x", "operator": "ana"}
    )
    assert late.status_code == 409  # an expired ticket cannot be answered


def test_after_the_operator_reply_the_interrupted_account_step_runs_and_is_delivered(db_path):
    from app.data import repository
    from app.llm.base import LLMResponse, ToolCall
    from app.state import Passage, Verdict

    passage = Passage(
        n=1, url="https://www.getnet.net/br/get-ajuda/x", title="Ajuda", text="t", score=1
    )
    llm = FakeLLM(
        {
            "router": [
                RouterDecision(
                    intents=["product", "account"],
                    confidence=0.9,
                    plan=["knowledge", "support"],
                    language="pt",
                )
            ],
            "knowledge": ["Invented A [1].", "Invented B [1]."],
            "verifier": [
                Verdict(grounded=False, unsupported_claims=["A"]),
                Verdict(grounded=False, unsupported_claims=["B"]),
            ],
            "support": [
                LLMResponse(tool_calls=[ToolCall("1", "get_receivables", {})]),
                "R$ 461,33 cai no dia 15.",
            ],
        }
    )
    client = TestClient(create_app(llm=llm, db_path=db_path, retriever=StubRetriever([passage])))
    first = client.post(
        "/chat",
        headers=MERCHANT,
        json={"message": "Como antecipar e quanto tenho a receber?", "user_id": "cliente1988"},
    ).json()
    tid, cid = first["handoff"]["ticket_id"], first["conversation_id"]
    assert "support" not in first["route"]  # the handoff interrupted the plan
    assert not [c for c in llm.calls if c["agent"] == "support"]

    reply = client.post(
        f"/operator/tickets/{tid}/reply",
        headers=ANA,
        json={"message": "A antecipação é feita no app.", "operator": "ana"},
    ).json()
    assert reply["pending_step"]["agent"] == "support"
    assert reply["pending_step"]["tools_used"] == ["get_receivables"]
    assert reply["pending_step"]["answer"] == "R$ 461,33 cai no dia 15."

    llm.add("router", RouterDecision(intents=["out_of_scope"], confidence=0.9, plan=["knowledge"]))
    nxt = client.post(
        "/chat",
        headers=MERCHANT,
        json={"message": "Obrigado", "user_id": "cliente1988", "conversation_id": cid},
    ).json()
    assert nxt["operator_reply"]["text"] == "A antecipação é feita no app."
    assert nxt["operator_reply"]["followup"] == "R$ 461,33 cai no dia 15."
    actions = [r["action"] for r in repository.audit_entries(db_path, tid)]
    assert actions == ["reply", "pending_step_executed"]


def test_no_pending_step_when_the_plan_had_no_account_part(db_path):
    llm = FakeLLM()
    client = TestClient(create_app(llm=llm, db_path=db_path, retriever=StubRetriever([])))
    tid, _ = _ticket(client, llm)
    reply = client.post(
        f"/operator/tickets/{tid}/reply", headers=ANA, json={"message": "ok", "operator": "ana"}
    ).json()
    assert reply["pending_step"] is None


def test_after_a_human_answered_thanks_does_not_open_a_new_ticket_but_a_new_request_does(db_path):
    """The video script: human requested → Ana claims (Bruno 409) → Ana replies → thanks."""
    human = RouterDecision(intents=["human"], confidence=0.9, plan=["escalation"])
    llm = FakeLLM({"router": [human, human, human, human]})  # history keeps saying "human"
    client = TestClient(create_app(llm=llm, db_path=db_path, retriever=StubRetriever([])))

    def say(message, cid=None):
        return client.post(
            "/chat",
            headers=MERCHANT,
            json={"message": message, "user_id": "cliente1988", "conversation_id": cid},
        ).json()

    first = say("I want to talk to a human agent.")
    tid, cid = first["handoff"]["ticket_id"], first["conversation_id"]
    assert (
        client.post(
            f"/operator/tickets/{tid}/claim", headers=ANA, json={"operator": "ana"}
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/operator/tickets/{tid}/claim", headers=BRUNO, json={"operator": "bruno"}
        ).status_code
        == 409
    )
    client.post(
        f"/operator/tickets/{tid}/reply",
        headers=ANA,
        json={"message": "Oi, sou a Ana.", "operator": "ana"},
    )

    thanks_pt = say("Obrigado, Ana.", cid)
    assert thanks_pt["operator_reply"]["text"] == "Oi, sou a Ana."
    assert thanks_pt["handoff"] is None and "escalation" not in thanks_pt["route"]
    assert thanks_pt["answer"].startswith("Por nada!")

    thanks_en = say("Thanks!", cid)
    assert thanks_en["handoff"] is None and thanks_en["answer"].startswith("You're welcome!")
    assert client.get("/operator/tickets", headers=ANA).json()["tickets"] == []

    again = say("quero falar com outro atendente", cid)
    assert again["handoff"] is not None and again["handoff"]["ticket_id"] != tid


def test_the_shared_key_cannot_act_in_a_named_operators_name(db_path):
    from app.data import repository

    llm = FakeLLM()
    client = TestClient(create_app(llm=llm, db_path=db_path, retriever=StubRetriever([])))
    tid, _ = _ticket(client, llm)
    claim = client.post(
        f"/operator/tickets/{tid}/claim", headers=OPERATOR, json={"operator": "ana"}
    )
    assert claim.json()["claimed_by"] == "shared-operator-key"  # not "ana"
    taken = client.post(
        f"/operator/tickets/{tid}/reply", headers=ANA, json={"message": "x", "operator": "ana"}
    )
    assert taken.status_code == 409  # Ana did not claim it; the shared key did
    reply = client.post(
        f"/operator/tickets/{tid}/reply", headers=OPERATOR, json={"message": "ok", "operator": "x"}
    )
    assert reply.status_code == 200
    actors = {(r["actor"], r["detail"]) for r in repository.audit_entries(db_path, tid)}
    assert actors == {("operator", "shared-operator-key")}
