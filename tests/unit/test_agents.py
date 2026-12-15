import json
import re
from datetime import date

import pytest

from app.agents import knowledge, router, support, synthesizer
from app.agents.common import TEMPLATES, Deps
from app.data.seed import seed
from app.llm.base import LLMResponse, ToolCall
from app.llm.fake import FakeLLM
from app.prompts import load_prompt
from app.state import Entities, Passage, RouterDecision
from tests.stubs import StubRetriever

TODAY = date(2026, 12, 16)


def decision(**kw):
    return RouterDecision(
        **({"intents": ["product"], "confidence": 0.9, "plan": ["knowledge"]} | kw)
    )


PASSAGES = [
    Passage(
        n=1, url="https://www.getnet.net/br/crediario", title="Crediário", text="Até 48x*", score=1
    ),
    Passage(n=2, url="https://www.getnet.net/br/blog/x", title="Blog", text="Outro", score=0.5),
]


@pytest.fixture
def db(tmp_path):
    path = str(tmp_path / "t.sqlite")
    seed(path, today=TODAY)
    return path


def deps(llm, retriever=None, db_path=""):
    return Deps(
        llm=llm, retriever=retriever or StubRetriever(PASSAGES), db_path=db_path, today=TODAY
    )


# --- router ------------------------------------------------------------------------------


def test_router_prompt_examples_match_the_output_contract():
    _, prompt = load_prompt("router")
    examples = re.findall(r"^\{.*\}$", prompt, re.M)
    assert len(examples) >= 5
    for raw in examples[1:]:  # the first one is the schema description
        RouterDecision.model_validate(json.loads(raw))


@pytest.mark.parametrize(
    ("raw", "plan"),
    [
        (
            decision(intents=["account", "product"], plan=["support", "knowledge"]),
            ["support", "knowledge"],
        ),
        (decision(intents=["account"], plan=["knowledge"]), ["knowledge", "support"]),
        (decision(intents=["account"], plan=["support", "support", "escalation"][:2]), ["support"]),
        (decision(intents=["human", "account"], plan=["support"]), ["escalation"]),
        (decision(intents=["product"], plan=["knowledge"]), ["knowledge"]),
    ],
)
def test_router_normalizes_the_plan(raw, plan):
    assert router.normalize(raw).plan == plan


@pytest.mark.owasp_llm01
def test_router_marks_injection_out_of_scope():
    d = router.normalize(decision(intents=["account"], plan=["support"], is_injection=True))
    assert d.intents == ["out_of_scope"]


# --- knowledge ---------------------------------------------------------------------------


def test_knowledge_sources_are_only_the_cited_passages():
    llm = FakeLLM({"knowledge": ["You can offer up to 48 installments [1]."]})
    out = knowledge.answer(
        {
            "decision": decision(search_query_pt="parcelas crediário"),
            "message_masked": "installments?",
        },
        deps(llm),
    )
    assert [s.url for s in out["sources"]] == ["https://www.getnet.net/br/crediario"]
    prompt = llm.calls[0]["messages"][1]["content"]
    assert "[1] Crediário (https://www.getnet.net/br/crediario)" in prompt


def test_knowledge_parses_grouped_citations():
    llm = FakeLLM({"knowledge": ["Smart has a touch screen [1, 2]."]})
    out = knowledge.answer({"decision": decision(), "message_masked": "smart?"}, deps(llm))
    assert len(out["sources"]) == 2


def test_knowledge_without_passages_says_it_could_not_confirm():
    out = knowledge.answer(
        {"decision": decision(), "message_masked": "bitcoin?"}, deps(FakeLLM(), StubRetriever([]))
    )
    assert out["drafts"] == [TEMPLATES["not_found"]]


def test_knowledge_uses_followup_query_from_support():
    retriever = StubRetriever(PASSAGES)
    llm = FakeLLM({"knowledge": ["Code ADQ 1-50 is a read error [1]."]})
    knowledge.answer(
        {
            "decision": decision(intents=["account"], plan=["support"]),
            "message_masked": "decline error",
            "followup_query": "Erro ADQ 1-50",
        },
        deps(llm, retriever),
    )
    assert retriever.queries == [("Erro ADQ 1-50", "Erro ADQ 1-50")]


def test_knowledge_web_question_calls_the_matching_tool(monkeypatch):
    monkeypatch.setattr(
        knowledge.web_tools,
        "get_exchange_rate",
        lambda c: {"pair": "EUR/BRL", "rate": 6.19, "as_of": "x", "source": "AwesomeAPI"},
    )
    llm = FakeLLM({"knowledge": ["1 EUR = R$ 6,19 (AwesomeAPI)."]})
    out = knowledge.answer(
        {
            "decision": decision(intents=["general_web"], entities=Entities(currency="EUR")),
            "message_masked": "euro today?",
        },
        deps(llm),
    )
    assert out["tools_used"] == ["get_exchange_rate"]
    assert out["sources"][0].url == "https://economia.awesomeapi.com.br"


# --- support -----------------------------------------------------------------------------


def test_support_runs_tools_for_the_authenticated_merchant_and_sets_followup(db):
    llm = FakeLLM(
        {
            "support": [
                LLMResponse(
                    tool_calls=[
                        ToolCall(
                            "c1",
                            "get_transactions",
                            {"status": "declined", "user_id": "cliente2000"},
                        )
                    ]
                ),
                "Your sale of R$ 89,90 was declined with code ADQ 1-50.",
            ]
        }
    )
    out = support.resolve(
        {
            "decision": decision(intents=["account"], plan=["support"]),
            "merchant_id": "cliente1988",
            "message_masked": "declined?",
        },
        deps(llm, db_path=db),
    )
    assert out["tools_used"] == ["get_transactions"]
    assert out["tool_results"][0]["result"]["transactions"][0]["decline_code"] == "ADQ 1-50"
    assert out["followup_query"] == "Erro ADQ 1-50 transação recusada"
    tool_msg = llm.calls[1]["messages"][-1]
    assert tool_msg["role"] == "tool" and "999.0" not in tool_msg["content"]


def test_support_stops_after_max_tool_calls(db):
    loop = LLMResponse(tool_calls=[ToolCall("c", "get_terminal_status", {})])
    llm = FakeLLM({"support": [loop] * 6 + ["done"]})
    out = support.resolve(
        {
            "decision": decision(intents=["account"], plan=["support"]),
            "merchant_id": "cliente1988",
            "message_masked": "machine?",
        },
        deps(llm, db_path=db),
    )
    assert len(out["tools_used"]) == support.MAX_TOOL_CALLS


# --- synthesizer -------------------------------------------------------------------------


def test_synthesizer_single_draft_needs_no_llm():
    out = synthesizer.synthesize(
        {"decision": decision(), "drafts": ["Up to 48x [1]."], "message_masked": "q"},
        deps(FakeLLM()),
    )
    assert out["answer"] == "Up to 48x [1]."


def test_synthesizer_sees_the_conversation_history():
    llm = FakeLLM({"synthesizer": ["Merged."]})
    history = [
        {"role": "user", "content": "earlier question"},
        {"role": "assistant", "content": "earlier answer"},
    ]
    synthesizer.synthesize(
        {
            "decision": decision(intents=["account"]),
            "drafts": ["a", "b"],
            "message_masked": "q",
            "history": history,
        },
        deps(llm),
    )
    assert [m["content"] for m in llm.calls[0]["messages"][1:3]] == [
        "earlier question",
        "earlier answer",
    ]


def test_synthesizer_merges_two_drafts_and_templates_out_of_scope():
    llm = FakeLLM({"synthesizer": ["Merged."]})
    out = synthesizer.synthesize(
        {"decision": decision(intents=["account"]), "drafts": ["a", "b"], "message_masked": "q"},
        deps(llm),
    )
    assert out["answer"] == "Merged."
    out = synthesizer.synthesize(
        {"decision": decision(intents=["out_of_scope"]), "drafts": [], "message_masked": "poem"},
        deps(llm),
    )
    assert out["answer"] == TEMPLATES["out_of_scope"]


def test_followup_prefers_the_error_code_from_data_over_the_product_query():
    state = {
        "decision": decision(
            intents=["account", "product"],
            plan=["support"],
            search_query_pt="código de erro venda recusada",
        )
    }
    results = [
        {"tool": "get_transactions", "result": {"transactions": [{"decline_code": "ADQ 1-50"}]}}
    ]
    assert support.followup_for(state, results) == "Erro ADQ 1-50 transação recusada"
    receivables = [{"tool": "get_receivables", "result": {"receivables": [{"net": 1}]}}]
    state["decision"] = decision(
        intents=["account", "product"], plan=["support"], search_query_pt="antecipação de vendas"
    )
    assert support.followup_for(state, receivables) == "antecipação de vendas"


def test_followup_keeps_the_error_code_when_the_same_tool_runs_twice():
    """Regression for the run-3 S08 failure: yesterday's declined sale, then today's empty
    list. The second call used to overwrite the first and the code was lost."""
    state = {"decision": decision(intents=["account"], plan=["support"])}
    results = [
        {
            "tool": "get_transactions",
            "result": {"date": "y", "transactions": [{"decline_code": "ADQ 1-50"}]},
        },
        {"tool": "get_transactions", "result": {"date": "t", "transactions": []}},
    ]
    assert support.followup_for(state, results) == "Erro ADQ 1-50 transação recusada"


def test_support_two_transaction_calls_still_send_knowledge_to_the_error_page(db):
    llm = FakeLLM(
        {
            "support": [
                LLMResponse(
                    tool_calls=[
                        ToolCall(
                            "c1", "get_transactions", {"date": "yesterday", "status": "declined"}
                        ),
                        ToolCall("c2", "get_transactions", {"date": "today", "status": "declined"}),
                    ]
                ),
                "Yesterday's sale of R$ 89,90 was declined with ADQ 1-50; none today.",
            ]
        }
    )
    out = support.resolve(
        {
            "decision": decision(intents=["account"], plan=["support"]),
            "merchant_id": "cliente1988",
            "message_masked": "decline error",
        },
        deps(llm, db_path=db),
    )
    assert out["tools_used"] == ["get_transactions", "get_transactions"]
    assert out["followup_query"] == "Erro ADQ 1-50 transação recusada"


@pytest.mark.owasp_llm06
@pytest.mark.owasp_llm10
def test_support_cuts_a_batch_of_tool_calls_at_the_limit(db):
    batch = LLMResponse(tool_calls=[ToolCall(f"c{i}", "get_terminal_status", {}) for i in range(5)])
    llm = FakeLLM({"support": [batch, "done"]})
    out = support.resolve(
        {
            "decision": decision(intents=["account"], plan=["support"]),
            "merchant_id": "cliente1988",
            "message_masked": "machine?",
        },
        deps(llm, db_path=db),
    )
    assert len(out["tools_used"]) == support.MAX_TOOL_CALLS
    tool_msgs = [m for m in llm.calls[1]["messages"] if m["role"] == "tool"]
    assert len(tool_msgs) == 5  # every tool call id gets an answer, as the API requires
    assert "limit" in tool_msgs[-1]["content"]


def test_escalation_after_rejection_keeps_the_support_answer(db):
    from app.agents import escalation
    from app.data import repository

    repository.create_conversation(db, "c-esc", "cliente1988", "now")
    state = {
        "conversation_id": "c-esc",
        "merchant_id": "cliente1988",
        "trace_id": "t",
        "message_masked": "decline?",
        "escalate_reason": "unverified_answer",
        "drafts": ["Your sale of R$ 89,90 was declined (ADQ 1-50).", TEMPLATES["not_found"]],
    }
    out = escalation.escalate(state, deps(FakeLLM(), db_path=db))
    assert out["drafts"][0] == "Your sale of R$ 89,90 was declined (ADQ 1-50)."
    assert out["drafts"][1] == escalation.UNVERIFIED and len(out["drafts"]) == 2


@pytest.mark.parametrize(
    "refusal",
    [
        "I could not confirm this in Getnet's official sources.",
        "Não consegui confirmar isso nas fontes oficiais da Getnet.",
    ],
)
def test_knowledge_refusal_is_detected_and_offers_a_human(refusal):
    out = knowledge.answer(
        {"decision": decision(), "message_masked": "pix without bank?"},
        deps(FakeLLM({"knowledge": [refusal]})),
    )
    assert out["drafts"][-1] == TEMPLATES["not_found"]  # offers the handoff
    assert out["sources"] == [] and out["refused"] is True


def test_support_and_synthesizer_prompts_have_examples():
    for name in ("support", "synthesizer"):
        assert "## Example" in load_prompt(name)[1], name
    assert "could not confirm" in load_prompt("synthesizer")[1].lower()


def test_weather_without_a_city_asks_for_it_instead_of_assuming_one(monkeypatch):
    called = []
    monkeypatch.setattr(
        knowledge.web_tools, "get_weather", lambda city, day: called.append(city) or {}
    )
    out = knowledge.answer(
        {"decision": decision(intents=["general_web"]), "message_masked": "Will it rain tomorrow?"},
        deps(FakeLLM()),
    )
    assert called == [] and "city" in out["drafts"][-1].lower()


def test_followup_uses_only_the_machine_the_question_names():
    from app.agents.support import followup_for

    terminals = {
        "tool": "get_terminal_status",
        "result": {
            "terminals": [
                {
                    "terminal_id": "T-7001-A",
                    "model": "Get Smart",
                    "status": "offline",
                    "last_error": "ADQ 9-01",
                },
                {
                    "terminal_id": "T-7001-B",
                    "model": "Get Clássica",
                    "status": "online",
                    "last_error": None,
                },
            ]
        },
    }
    state = {"decision": decision(intents=["account"], plan=["support"])}
    asked_ok = {**state, "message_masked": "Is my Get Clássica online right now?"}
    assert followup_for(asked_ok, [terminals]) is None  # the asked machine is fine
    asked_broken = {**state, "message_masked": "Why is my Get Smart not connecting?"}
    assert "ADQ 9-01" in followup_for(asked_broken, [terminals])
    none_named = {**state, "message_masked": "Are my machines working?"}
    assert "ADQ 9-01" in followup_for(none_named, [terminals])


def _account_state(message="How much will I receive tomorrow?"):
    return {
        "decision": decision(intents=["account"], plan=["support"]),
        "message_masked": message,
        "merchant_id": "cliente1988",
        "route": [],
    }


def test_support_without_a_tool_call_is_asked_once_more_and_then_answers_from_data(db):
    llm = FakeLLM(
        {
            "support": [
                "I can't access accounts.",  # no tool call
                LLMResponse(tool_calls=[ToolCall("1", "get_receivables", {})]),
                "R$ 461,33 will be deposited.",
            ]
        }
    )
    out = support.resolve(_account_state(), deps(llm, db_path=db))
    assert out["tools_used"] == ["get_receivables"]
    assert out["drafts"][-1] == "R$ 461,33 will be deposited."
    sent = llm.calls[1]["messages"]  # the same list, appended to later in the loop
    assert any("call the tools" in (m.get("content") or "") for m in sent)


def test_support_that_still_reads_no_data_says_so_and_offers_a_human(db):
    from app.llm.degraded import TEXT

    llm = FakeLLM({"support": ["Your deposit is on Friday.", "It is on Friday."]})
    out = support.resolve(_account_state(), deps(llm, db_path=db))
    assert out["tools_used"] == [] and len(llm.calls) == 2
    assert out["drafts"][-1] == TEXT["en"]["no_account_data"]  # never an account answer sans data


def _passage(title, url):
    return Passage(n=1, url=url, title=title, text="t", score=1)


def test_an_error_code_without_its_page_or_data_is_not_explained():
    from app.agents.synthesizer import unsupported_codes

    state = {  # F04 shape: the merchant asks about a code; no page for it was retrieved
        "decision": decision(intents=["account"], plan=["support"]),
        "passages": [_passage("Wi-Fi", "https://www.getnet.net/br/get-ajuda/configuracoes/wifi")],
        "tool_results": [{"tool": "get_terminal_status", "result": {"terminals": []}}],
    }
    answer = (
        "Your card machine is online. Error code ADQ 4-91 indicates a communication timeout. "
        "Please restart your machine."
    )
    out = unsupported_codes(answer, state)
    assert "timeout" not in out and "Your card machine is online." in out
    assert "I couldn't find the official page for code ADQ 4-91" in out


def test_codes_backed_by_a_page_or_by_the_merchant_data_are_kept():
    from app.agents.synthesizer import unsupported_codes

    page = _passage(
        "Erro ADQ 1-50: Erro de leitura",
        "https://www.getnet.net/br/get-ajuda/erros-na-maquininha/erro-adq-1-50",
    )
    data = {"tool": "get_terminal_status", "result": {"terminals": [{"last_error": "ADQ 1-84"}]}}
    state = {"decision": decision(), "passages": [page], "tool_results": [data]}
    answer = "ADQ 1-50 is a card read error [1]. Your machine reported ADQ 1-84 yesterday."
    assert unsupported_codes(answer, state) == answer


def test_the_notice_follows_the_message_language():
    from app.agents.synthesizer import unsupported_codes

    state = {"decision": decision(language="pt"), "passages": [], "tool_results": []}
    out = unsupported_codes("O erro ADQ 9-99 é falta de papel.", state)
    assert out == (
        "Não encontrei a página oficial do código ADQ 9-99; posso mostrar os passos gerais ou "
        "chamar um atendente."
    )


def _two(prefix):
    return LLMResponse(
        tool_calls=[ToolCall(f"{prefix}{i}", "get_terminal_status", {}) for i in range(2)]
    )


def test_at_the_tool_limit_the_answer_is_written_from_the_data_already_read(db):
    more = LLMResponse(tool_calls=[ToolCall("c0", "get_transactions", {})])
    llm = FakeLLM({"support": [_two("a"), _two("b"), more, "T-1988-A is offline."]})
    out = support.resolve(_account_state("Are my machines ok?"), deps(llm, db_path=db))
    assert out["tools_used"] == ["get_terminal_status"] * 4  # the 5th call was not executed
    assert out["drafts"][-1] == "T-1988-A is offline."
    last = llm.calls[-1]
    assert last["tools"] is None  # the closing call offers no tools
    assert "limit of 4 tool calls" in last["messages"][-1]["content"]


def test_at_the_tool_limit_an_empty_reply_falls_back_to_the_data(db):
    more = LLMResponse(tool_calls=[ToolCall("c0", "get_transactions", {})])
    llm = FakeLLM({"support": [_two("a"), _two("b"), more, ""]})
    out = support.resolve(_account_state("Are my machines ok?"), deps(llm, db_path=db))
    assert out["drafts"][-1].startswith("Your account data:")
    assert "T-1988-A" in out["drafts"][-1]
