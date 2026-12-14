"""AC-M1: conversation memory with ownership."""

import pytest

from app.llm.fake import FakeLLM
from app.state import RouterDecision, Verdict
from tests.api.test_chat_flow import CREDIARIO, make_client

KEY_1988 = {"X-API-Key": "demo-key-cliente1988"}
KEY_2000 = {"X-API-Key": "demo-key-cliente2000"}


def product(**kw):
    return RouterDecision(intents=["product"], confidence=0.9, plan=["knowledge"], **kw)


@pytest.mark.owasp_llm02
def test_follow_up_sees_previous_turns_and_other_merchant_gets_404(db_path):
    llm = FakeLLM(
        {
            "router": [product(), product()],
            "knowledge": ["Up to 48x [1].", "Yes, via the app [1]."],
            "verifier": [Verdict(grounded=True)] * 2,
        }
    )
    client = make_client(db_path, llm, [CREDIARIO])
    first = client.post(
        "/chat",
        headers=KEY_1988,
        json={
            "message": "Meu CPF é 529.982.247-25, quantas parcelas no crediário?",
            "user_id": "cliente1988",
        },
    ).json()
    cid = first["conversation_id"]
    client.post(
        "/chat",
        headers=KEY_1988,
        json={"message": "And can I advance it?", "user_id": "cliente1988", "conversation_id": cid},
    )

    second_knowledge_call = [c for c in llm.calls if c["agent"] == "knowledge"][1]
    assert "Up to 48x [1]." in [m["content"] for m in second_knowledge_call["messages"]]
    second_router_call = [c for c in llm.calls if c["agent"] == "router"][1]
    contents = [m["content"] for m in second_router_call["messages"]]
    assert "Up to 48x [1]." in contents  # previous assistant turn is in context
    assert not any("529.982.247-25" in c for c in contents)  # stored masked

    history = client.get(f"/conversations/{cid}", headers=KEY_1988).json()["messages"]
    assert [m["role"] for m in history] == ["user", "assistant", "user", "assistant"]

    assert client.get(f"/conversations/{cid}", headers=KEY_2000).status_code == 404
    r = client.post(
        "/chat",
        headers=KEY_2000,
        json={"message": "hi", "user_id": "cliente2000", "conversation_id": cid},
    )
    assert r.status_code == 404


@pytest.mark.owasp_llm02
def test_failed_request_is_stored_masked_not_as_blocked(db_path, monkeypatch):
    from app import main as main_module

    llm = FakeLLM({"router": [RuntimeError("boom")]})
    client = make_client(db_path, llm, [CREDIARIO])
    # Make the degraded graph fail too, so both graphs fail.
    real_build = main_module.build_graph

    def failing_build(deps, **kwargs):
        graph = real_build(deps, **kwargs)
        if deps.llm is None:

            class Broken:
                def invoke(self, state):
                    raise RuntimeError("degraded down")

            return Broken()
        return graph

    monkeypatch.setattr(main_module, "build_graph", failing_build)
    client = make_client(db_path, llm, [CREDIARIO])
    body = client.post(
        "/chat",
        headers=KEY_1988,
        json={"message": "Meu CPF é 529.982.247-25, quando cai?", "user_id": "cliente1988"},
    ).json()
    stored = client.get(f"/conversations/{body['conversation_id']}", headers=KEY_1988).json()
    user_turn = stored["messages"][0]["content"]
    assert "blocked" not in user_turn and "529.982.247-25" not in user_turn
