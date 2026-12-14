"""Shared fixtures. Modules under test are imported lazily so a missing module
fails only the tests that need it (red phase of the spec-driven workflow)."""

import pytest

from app.llm.fake import FakeLLM
from app.state import RouterDecision


@pytest.fixture
def db_path(tmp_path):
    from app.data.seed import seed

    path = tmp_path / "test.sqlite"
    seed(str(path))
    return str(path)


@pytest.fixture
def demo_keys():
    from app.data.seed import DEMO_KEYS

    return DEMO_KEYS


@pytest.fixture
def fake_llm():
    return FakeLLM()


@pytest.fixture
def client(db_path, fake_llm):
    from fastapi.testclient import TestClient

    from app.main import create_app
    from tests.stubs import StubRetriever

    return TestClient(create_app(llm=fake_llm, db_path=db_path, retriever=StubRetriever([])))


def account_decision(**kw):
    defaults = dict(intents=["account"], confidence=0.9, plan=["support"])
    return RouterDecision(**(defaults | kw))
