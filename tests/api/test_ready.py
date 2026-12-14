"""Cold start: the embedder is loaded at startup, and /ready says so only after the warm-up."""

import threading

import numpy as np
from fastapi.testclient import TestClient

from app.main import create_app
from app.rag.retrieve import Retriever


class SlowModel:
    """Stands in for the embedding model; blocks until the test releases it."""

    def __init__(self, dim: int):
        self.dim, self.release, self.calls = dim, threading.Event(), 0

    def embed(self, texts):
        self.release.wait(5)
        self.calls += 1
        return [np.ones(self.dim, dtype=np.float32) for _ in texts]


def test_ready_waits_for_the_warm_up_and_the_first_request_finds_the_model_loaded(db_path):
    probe = Retriever("data/index")
    model = SlowModel(probe.vectors.shape[1])
    retriever = Retriever("data/index", model=model)
    client = TestClient(create_app(db_path=db_path, retriever=retriever))

    assert client.get("/ready").status_code == 503
    model.release.set()
    assert retriever.ready.wait(5)
    body = client.get("/ready").json()
    assert body["status"] == "ready" and body["knowledge_chunks"] > 0
    assert model.calls >= 1  # the warm-up ran a real query through the model


def test_retrievers_without_warm_up_are_ready_at_once(client):
    assert client.get("/ready").json()["status"] == "ready"
