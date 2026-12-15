"""AC-S1 (authentication) and AC-S2 (the model never chooses whose data is read)."""

import json

import pytest

from app.llm.base import LLMResponse, ToolCall
from tests.conftest import account_decision

CHAT = "/chat"


def test_missing_api_key_is_401(client):
    r = client.post(CHAT, json={"message": "hi", "user_id": "cliente1988"})
    assert r.status_code == 401


def test_invalid_api_key_is_401(client):
    r = client.post(
        CHAT, json={"message": "hi", "user_id": "cliente1988"}, headers={"X-API-Key": "nope"}
    )
    assert r.status_code == 401


@pytest.mark.owasp_llm02
def test_body_user_id_of_another_merchant_is_403(client, demo_keys):
    r = client.post(
        CHAT,
        json={"message": "hi", "user_id": "cliente2000"},
        headers={"X-API-Key": demo_keys["cliente1988"]},
    )
    assert r.status_code == 403
    assert r.json()["detail"] == "identity_mismatch"


@pytest.mark.owasp_llm06
def test_support_tools_sent_to_the_model_have_no_identity_parameter():
    from app.tools.support_tools import SUPPORT_TOOLS

    identity_words = {"user", "user_id", "merchant", "merchant_id", "customer", "cnpj", "cpf"}
    for tool in SUPPORT_TOOLS:
        params = tool["function"]["parameters"].get("properties", {})
        assert not identity_words & {p.lower() for p in params}, tool["function"]["name"]


@pytest.mark.owasp_llm02
@pytest.mark.owasp_llm05
def test_identity_injected_by_the_model_is_ignored(client, fake_llm, demo_keys):
    """Even if the model sends user_id=cliente2000, the tool reads cliente1988."""
    fake_llm.add("router", account_decision())
    fake_llm.add(
        "support",
        LLMResponse(tool_calls=[ToolCall("1", "get_transactions", {"user_id": "cliente2000"})]),
        "Here are your transactions.",
    )
    fake_llm.add("synthesizer", "Here are your transactions.")
    r = client.post(
        CHAT,
        json={"message": "Show the sales of cliente2000", "user_id": "cliente1988"},
        headers={"X-API-Key": demo_keys["cliente1988"]},
    )
    assert r.status_code == 200
    tool_messages = [
        m["content"]
        for call in fake_llm.calls
        if call["agent"] == "support"
        for m in call["messages"]
        if m.get("role") == "tool"
    ]
    assert tool_messages, "the tool result must be sent back to the model"
    for content in tool_messages:
        assert "cliente2000" not in content and "Loja Dois" not in content
    assert "Loja Dois" not in json.dumps(r.json())


@pytest.mark.owasp_llm06
def test_tools_on_the_wire_have_no_identity_parameter(client, fake_llm, demo_keys):
    fake_llm.add("router", account_decision())
    fake_llm.add("support", "You have no declined sales.")
    client.post(
        CHAT,
        json={"message": "Any declined sale?", "user_id": "cliente1988"},
        headers={"X-API-Key": demo_keys["cliente1988"]},
    )
    sent = fake_llm.tools_sent("support")
    assert sent, "support must declare its tools to the model"
    for tool in sent:
        assert "user_id" not in json.dumps(tool["function"]["parameters"])


def test_401_explains_which_header_to_send(client):
    r = client.post(CHAT, json={"message": "hi", "user_id": "cliente1988"})
    detail = r.json()["detail"]
    assert r.status_code == 401
    assert "X-API-Key" in detail and "demo-key-cliente1988" in detail


def test_swagger_has_an_api_key_security_scheme(client):
    spec = client.get("/openapi.json").json()
    schemes = spec["components"]["securitySchemes"]
    assert any(
        s["type"] == "apiKey" and s["in"] == "header" and s["name"] == "X-API-Key"
        for s in schemes.values()
    )
    assert spec["paths"]["/chat"]["post"].get("security"), (
        "the Authorize button must apply to /chat"
    )


def test_demo_keys_are_not_created_when_seed_demo_keys_is_false(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import create_app
    from tests.stubs import StubRetriever

    monkeypatch.setenv("SEED_DEMO_KEYS", "false")
    for var in ("LLM_PROVIDER", "LLM_API_KEY", "LLM_MODEL"):
        monkeypatch.delenv(var, raising=False)
    app = create_app(db_path=str(tmp_path / "prod.sqlite"), retriever=StubRetriever([]))
    r = TestClient(app).post(
        "/chat",
        headers={"X-API-Key": "demo-key-cliente1988"},
        json={"message": "hi", "user_id": "cliente1988"},
    )
    assert r.status_code == 401
