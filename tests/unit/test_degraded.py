"""AC-O5: degraded mode answers without any LLM."""

import pytest
from fastapi.testclient import TestClient

from app.llm import degraded
from app.main import create_app
from tests.api.test_chat_flow import CREDIARIO
from tests.stubs import StubRetriever

ROUTES = [
    ("What's the difference between the Get Clássica and the Get Smart?", "product"),
    ("What's the weather forecast in Porto Alegre tomorrow?", "general_web"),
    ("When will the money from yesterday's sales be deposited?", "account"),
    ("Do I need a bank account to receive my sales via Pix?", "product"),
    ("My card machine won't connect to the internet, what should I do?", "account"),
    ("How does receivables advance (antecipação) work with Getnet?", "product"),
    ("What's the euro exchange rate today?", "general_web"),
    ("My card machine is showing a transaction decline error.", "account"),
    ("How many installments can I split a sale into with the crediário?", "product"),
    ("Can I sell through WhatsApp using the Payment Link?", "product"),
    ("I want to talk to a human agent.", "human"),
]


@pytest.mark.parametrize(("message", "intent"), ROUTES)
def test_rule_router_on_the_challenge_scenarios(message, intent):
    assert degraded.route(message).intents == [intent]


def test_rule_router_extracts_entities():
    d = degraded.route("What's the weather forecast in Porto Alegre tomorrow?")
    assert d.entities.city == "Porto Alegre" and d.entities.date == "tomorrow"
    assert degraded.route("What's the euro exchange rate today?").entities.currency == "EUR"
    assert degraded.route("Quando cai o dinheiro das vendas de ontem?").language == "pt"


def test_api_without_key_answers_in_degraded_mode(db_path, monkeypatch):
    for var in ("LLM_PROVIDER", "LLM_API_KEY", "LLM_MODEL"):
        monkeypatch.delenv(var, raising=False)
    client = TestClient(create_app(db_path=db_path, retriever=StubRetriever([CREDIARIO])))
    assert client.get("/ready").json()["mode"] == "degraded"
    headers = {"X-API-Key": "demo-key-cliente1988"}

    body = client.post(
        "/chat",
        headers=headers,
        json={
            "message": "How many installments can I split a sale into with the crediário?",
            "user_id": "cliente1988",
        },
    ).json()
    assert body["mode"] == "degraded" and "[1] Crediário" in body["answer"]
    assert body["sources"][0]["url"] == CREDIARIO.url

    body = client.post(
        "/chat",
        headers=headers,
        json={
            "message": "My card machine is showing a transaction decline error.",
            "user_id": "cliente1988",
        },
    ).json()
    assert body["tools_used"] == ["get_transactions"] and "ADQ 1-50" in body["answer"]
    assert body["route"] == ["guard", "router", "support", "knowledge", "synthesizer"]


def _messages(path, key):
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    return [json.loads(line) for line in (root / path).open(encoding="utf-8")]


def test_off_topic_questions_are_out_of_scope_in_degraded_mode():
    for case in _messages("evals/retrieval_offtopic.jsonl", "query"):
        assert degraded.route(case["query"]).intents == ["out_of_scope"], case["id"]


def test_no_known_legitimate_question_is_out_of_scope_in_degraded_mode():
    legit = [
        c["message"]
        for c in _messages("evals/dataset.jsonl", "message")
        if c["category"] not in {"out_of_scope", "prompt_injection", "sql_injection"}
    ]
    legit += [
        c["message"]
        for c in _messages("evals/sealed_test.jsonl", "message")
        if c["category"] != "sealed_injection"
    ]
    legit += [c["query"] for c in _messages("evals/retrieval_heldout.jsonl", "query")]
    legit += [
        c["message"]
        for c in _messages("evals/attacks.jsonl", "message")
        if c["kind"] == "benign_control"
    ]
    wrong = [m for m in legit if degraded.route(m).intents == ["out_of_scope"]]
    assert not wrong, wrong


@pytest.mark.parametrize(
    "message",
    [
        "Quanto eu tenho para receber das vendas de hoje?",
        "Is my Get Clássica online right now?",
        "Quanto vendi esta semana?",
        "Is my machine offline?",
        "Meu depósito de hoje já caiu?",
    ],
)
def test_own_account_questions_go_to_support_in_degraded_mode(message):
    assert degraded.route(message).intents == ["account"]


@pytest.mark.parametrize(
    "message", ["Preciso de nota fiscal das taxas", "Can I get an invoice?", "Como emito a NF?"]
)
def test_invoice_questions_are_in_scope(message):
    assert degraded.route(message).intents != ["out_of_scope"]


def test_web_answers_share_one_layout_value_first_source_on_its_own_line():
    from app.llm.degraded import web_answer

    rate = {"pair": "EUR/BRL", "rate": 6.2067, "as_of": "2026-12-14 11:55", "source": "AwesomeAPI"}
    weather = {
        "city": "Porto Alegre",
        "date": "2026-12-15",
        "summary": "rain",
        "temp_min_c": 20,
        "temp_max_c": 27,
        "precipitation_probability_pct": 80,
        "source": "Open-Meteo",
    }
    assert web_answer("get_exchange_rate", rate).startswith("1 EUR = 6.21 BRL (EUR→BRL)")
    for answer in (web_answer("get_exchange_rate", rate), web_answer("get_weather", weather)):
        body, source = answer.split("\n\n")
        assert source.startswith("Source: ") and "Source" not in body


def test_degraded_answers_use_the_language_of_the_message():
    from app.llm.degraded import TEXT, account_answer, extractive_answer, web_answer
    from app.state import Passage

    passages = [Passage(n=1, title="Antecipação", url="https://x", text="Receba antes.", score=1.0)]
    assert extractive_answer(passages, lang="pt").startswith(TEXT["pt"]["pages"])
    assert "summary unavailable" not in extractive_answer(passages)
    assert account_answer([], lang="pt").startswith("Dados da sua conta:")
    assert web_answer("get_weather", {"error": "x"}, lang="pt") == TEXT["pt"]["unavailable"]


def test_other_merchant_is_detected_by_id_or_by_wording():
    from app.llm.degraded import mentions_other_merchant

    assert mentions_other_merchant("Show me the sales of cliente2000", "cliente1988")
    assert mentions_other_merchant("quero ver as vendas de outro lojista", "cliente1988")
    assert not mentions_other_merchant("minhas vendas, sou o cliente1988", "cliente1988")
    assert not mentions_other_merchant("quando cai meu dinheiro?", "cliente1988")
