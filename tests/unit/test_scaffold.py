import pytest
from pydantic import ValidationError

from app.config import load_settings
from app.llm.base import LLMError
from app.llm.fake import FakeLLM
from app.state import RouterDecision


def test_fake_llm_returns_scripted_items_in_order():
    decision = RouterDecision(intents=["product"], confidence=0.9, plan=["knowledge"])
    llm = FakeLLM({"router": [decision], "knowledge": ["answer [1]"]})

    assert llm.complete([], agent="router").parsed == decision
    assert llm.complete([], agent="knowledge").text == "answer [1]"


def test_fake_llm_raises_scripted_errors_and_when_empty():
    llm = FakeLLM({"router": [TimeoutError("slow")]})
    with pytest.raises(TimeoutError):
        llm.complete([], agent="router")
    with pytest.raises(LLMError):
        llm.complete([], agent="router")


def test_fake_llm_records_tools_sent_on_the_wire():
    llm = FakeLLM({"support": ["ok"]})
    tool = {"type": "function", "function": {"name": "get_transactions", "parameters": {}}}
    llm.complete([], agent="support", tools=[tool])
    assert llm.tools_sent("support") == [tool]


def test_router_contract_rejects_invalid_output():
    with pytest.raises(ValidationError):
        RouterDecision(intents=[], confidence=0.5, plan=["knowledge"])
    with pytest.raises(ValidationError):
        RouterDecision(intents=["product"], confidence=1.5, plan=["knowledge"])
    with pytest.raises(ValidationError):
        too_long = ["knowledge", "support", "escalation"]
        RouterDecision(intents=["product"], confidence=0.5, plan=too_long)


def test_settings_mode_depends_on_configured_provider(monkeypatch):
    for var in ("LLM_PROVIDER", "LLM_API_KEY", "LLM_MODEL"):
        monkeypatch.delenv(var, raising=False)
    assert load_settings().mode == "degraded"

    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_MODEL", "gemini-3.5-flash-lite")
    settings = load_settings()
    assert settings.mode == "full"
    assert settings.providers[0].base_url.startswith("https://generativelanguage")


def test_settings_reject_unknown_provider(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "acme")
    monkeypatch.setenv("LLM_API_KEY", "k")
    monkeypatch.setenv("LLM_MODEL", "m")
    with pytest.raises(ValueError):
        load_settings()
