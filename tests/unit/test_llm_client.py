"""Quota exhausted (429) and provider down: retry, fallback provider, then LLMError."""

import httpx
import openai
import pytest

from app.config import ProviderConfig
from app.llm import openai_compat
from app.llm.base import LLMError, LLMResponse
from app.llm.openai_compat import OpenAICompatClient

REQ = httpx.Request("POST", "https://example.test")


def status_error(code: int) -> openai.APIStatusError:
    return openai.APIStatusError("err", response=httpx.Response(code, request=REQ), body=None)


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(openai_compat.time, "sleep", lambda s: None)


def client(*names):
    return OpenAICompatClient([ProviderConfig(n, "k", "m") for n in names], retries=2)


def scripted(monkeypatch, c, outcomes):
    calls = []

    def fake_call(provider, messages, schema, tools):
        calls.append(provider.name)
        item = outcomes.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setattr(c, "_call", fake_call)
    return calls


def test_quota_429_is_retried_then_succeeds(monkeypatch):
    c = client("gemini")
    calls = scripted(monkeypatch, c, [status_error(429), LLMResponse(text="ok")])
    assert c.complete([], agent="router").text == "ok"
    assert calls == ["gemini", "gemini"]


def test_client_error_is_not_retried_and_falls_to_next_provider(monkeypatch):
    c = client("gemini", "groq")
    calls = scripted(monkeypatch, c, [status_error(400), LLMResponse(text="from groq")])
    assert c.complete([], agent="router").text == "from groq"
    assert calls == ["gemini", "groq"]


def test_provider_down_everywhere_raises_llm_error(monkeypatch):
    c = client("gemini", "groq")
    scripted(monkeypatch, c, [status_error(503)] * 3 + [httpx.ConnectError("down")] * 3)
    with pytest.raises(LLMError):
        c.complete([], agent="router")
