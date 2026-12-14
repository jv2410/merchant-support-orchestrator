"""Retriever over the committed index with a fake embedder (no model download)."""

import hashlib

import numpy as np
import pytest

from app.rag.glossary import to_portuguese_query
from app.rag.retrieve import Retriever


class FakeEmbedder:
    """Deterministic vectors; makes the embedding side neutral so BM25 logic is tested."""

    def embed(self, texts):
        for t in texts:
            seed = int.from_bytes(hashlib.sha256(t.encode()).digest()[:4], "big")
            rng = np.random.default_rng(seed)  # stable across processes (hash() is not)
            yield rng.standard_normal(384).astype(np.float32)


@pytest.fixture(scope="module")
def retriever():
    return Retriever("data/index", model=FakeEmbedder())


def test_glossary_adds_portuguese_terms():
    q = to_portuguese_query("How does receivables advance work?")
    assert "antecipação" in q and "recebíveis" in q


def test_portuguese_query_finds_crediario(retriever):
    urls = [p.url for p in retriever.search("installments crediário", "parcelas crediário 48x")]
    assert any(u.endswith("/solucoes-financeiras/crediario") for u in urls)


def test_exact_error_code_page_ranks_first(retriever):
    passages = retriever.search("transaction declined", "Erro ADQ 1-50 transação recusada")
    assert passages[0].url.endswith("/erros-na-maquininha/erro-adq-1-50")


def test_results_are_numbered_capped_per_url_and_limited(retriever):
    passages = retriever.search("chargeback", "chargeback contestação de venda", k=5)
    assert [p.n for p in passages] == list(range(1, len(passages) + 1))
    assert len(passages) <= 5
    urls = [p.url for p in passages]
    assert max(urls.count(u) for u in urls) <= 2


def test_irrelevant_query_returns_nothing_from_bm25_side(retriever):
    assert retriever.search("zzzz qqqq", "zzzz qqqq") == []


def test_help_page_wording_ranks_the_advance_help_pages_on_top(retriever):
    # Fake embeddings here (random cosine side), so the bar is top 3; with the real model
    # the help page is 1st (measured offline).
    hits = retriever.search("antecipação de vendas como antecipar pelo app")
    assert any("/get-ajuda/antecipacao-de-vendas" in h.url for h in hits[:3])


def test_get_conta_query_finds_a_get_conta_page_in_the_top_3(retriever):
    hits = retriever.search("receber vendas Pix sem conta bancária Get Conta conta digital")
    assert any("get-conta" in h.url for h in hits[:3])
