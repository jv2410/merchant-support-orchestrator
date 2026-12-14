"""Per-key rate limit (token bucket): 429 with Retry-After; keys are independent."""

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.ratelimit import RateLimiter
from tests.stubs import StubRetriever


@pytest.mark.owasp_llm10
def test_bucket_refills_over_time():
    clock = [0.0]
    limiter = RateLimiter(per_minute=2, now=lambda: clock[0])
    assert limiter.check("k")[0] and limiter.check("k")[0]
    allowed, retry = limiter.check("k")
    assert not allowed and retry > 0
    clock[0] += 31  # half a minute refills one token at 2/min
    assert limiter.check("k")[0]


@pytest.mark.owasp_llm10
def test_chat_and_operator_endpoints_return_429_per_key(db_path, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_PER_MIN", "2")
    for var in ("LLM_PROVIDER", "LLM_API_KEY", "LLM_MODEL"):
        monkeypatch.delenv(var, raising=False)
    client = TestClient(create_app(db_path=db_path, retriever=StubRetriever([])))
    merchant = {"X-API-Key": "demo-key-cliente1988"}
    body = {"message": "hi", "user_id": "cliente1988"}
    codes = [client.post("/chat", headers=merchant, json=body).status_code for _ in range(3)]
    assert codes == [200, 200, 429]
    limited = client.post("/chat", headers=merchant, json=body)
    assert int(limited.headers["Retry-After"]) >= 1

    other = client.post(
        "/chat",
        headers={"X-API-Key": "demo-key-cliente2000"},
        json={"message": "hi", "user_id": "cliente2000"},
    )
    assert other.status_code == 200  # another key has its own bucket

    operator = {"X-API-Key": "demo-key-operator"}
    ops = [client.get("/operator/tickets", headers=operator).status_code for _ in range(3)]
    assert ops == [200, 200, 429]


def test_zero_disables_the_limit(db_path, monkeypatch):
    monkeypatch.setenv("RATE_LIMIT_PER_MIN", "0")
    client = TestClient(create_app(db_path=db_path, retriever=StubRetriever([])))
    codes = {
        client.get("/operator/tickets", headers={"X-API-Key": "demo-key-operator"}).status_code
        for _ in range(5)
    }
    assert codes == {200}


@pytest.mark.owasp_llm10
def test_failed_auth_attempts_are_limited_per_ip(db_path, monkeypatch):
    monkeypatch.setenv("AUTH_FAIL_PER_MIN", "2")
    client = TestClient(create_app(db_path=db_path, retriever=StubRetriever([])))
    body = {"message": "hi", "user_id": "cliente1988"}
    codes = [
        client.post("/chat", headers={"X-API-Key": f"guess-{i}"}, json=body).status_code
        for i in range(3)
    ]
    assert codes == [401, 401, 429]
