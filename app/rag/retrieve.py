"""Hybrid retrieval: BM25 on the Portuguese query + embeddings (EN and PT), fused by RRF."""

import json
import re
import threading
import time
from pathlib import Path

import bm25s
import numpy as np

from app.rag.glossary import to_portuguese_query
from app.rag.text import tokenize
from app.state import Passage

RRF_K = 60
CANDIDATES = 20
BLOG_FACTOR = 0.8  # official help and product pages rank above blog posts
MIN_COSINE = 0.35  # below this, an embedding-only hit is not relevant
MAX_PER_URL = 2
SHORT_CHARS, SHORT_FACTOR = 250, 0.5  # menu-like chunks: names without content
TITLE_BOOST = 1.3  # page title shares a content word with the query
CODE_BOOST = 3.0  # page titled with the exact error code asked about
ERROR_CODE = re.compile(r"\b(?:ADQ|S)\s?-?\s?\d{1,4}(?:-\d{1,4})?\b", re.I)


class Retriever:
    def __init__(self, index_dir: str = "data/index", model=None):
        index = Path(index_dir)
        self.chunks = [json.loads(line) for line in (index / "chunks.jsonl").open(encoding="utf-8")]
        self.bm25 = bm25s.BM25.load(str(index / "bm25"))
        self.vectors = np.load(index / "embeddings.npy")
        self._model = model
        self._lock = threading.Lock()
        self.ready = threading.Event()

    @property
    def model(self):
        with self._lock:  # the startup warm-up and a first request must not load it twice
            if self._model is None:
                from app.rag.index import embedder

                self._model = embedder()
        return self._model

    def warm_up(self) -> float:
        """Loads the embedding model and runs one query, so the first request is not slow."""
        started = time.perf_counter()
        try:  # the model itself, not app.rag.index.embed, which a replay records and serves
            list(self.model.embed(["maquininha"]))
        finally:
            self.ready.set()
        return time.perf_counter() - started

    def search(self, query: str, query_pt: str = "", k: int = 5) -> list[Passage]:
        """Top-k passages for `query`; `query_pt` is the Portuguese rewrite from the router."""
        query_pt = query_pt or to_portuguese_query(query)

        bm25_rank, bm25_hit = self._bm25(query_pt)
        emb_rank, cosine = self._embeddings([query, query_pt])

        fused: dict[int, float] = {}
        for ranking in (bm25_rank, emb_rank):
            for pos, idx in enumerate(ranking):
                fused[idx] = fused.get(idx, 0.0) + 1.0 / (RRF_K + pos + 1)
        query_words = {w for w in tokenize(query_pt) if len(w) > 4}
        codes = {c.upper().replace(" ", "") for c in ERROR_CODE.findall(f"{query} {query_pt}")}
        for idx in fused:
            if "/blog/" in self.chunks[idx]["url"]:
                fused[idx] *= BLOG_FACTOR
            if query_words & set(tokenize(self.chunks[idx]["title"])):
                fused[idx] *= TITLE_BOOST
            if len(self.chunks[idx]["text"]) < SHORT_CHARS:
                fused[idx] *= SHORT_FACTOR
            title = self.chunks[idx]["title"].upper().replace(" ", "")
            if codes and any(code in title for code in codes):
                fused[idx] *= CODE_BOOST

        passages, per_url = [], {}
        for idx in sorted(fused, key=lambda i: (-round(fused[i], 9), i)):
            if idx not in bm25_hit and cosine[idx] < MIN_COSINE:
                continue
            chunk = self.chunks[idx]
            if per_url.get(chunk["url"], 0) >= MAX_PER_URL:
                continue  # long FAQ pages would otherwise fill every slot
            per_url[chunk["url"]] = per_url.get(chunk["url"], 0) + 1
            passages.append(
                Passage(
                    n=len(passages) + 1,
                    url=chunk["url"],
                    title=chunk["title"],
                    text=chunk["text"],
                    score=round(fused[idx], 5),
                )
            )
            if len(passages) == k:
                break
        return passages

    def _bm25(self, query: str) -> tuple[list[int], set[int]]:
        tokens = tokenize(query)
        if not tokens:
            return [], set()
        ids, scores = self.bm25.retrieve(
            [tokens], k=min(CANDIDATES, len(self.chunks)), show_progress=False
        )
        # Equal scores (chunks of one page) come out of the top-k selection in an order
        # that depends on the CPU; sort by rounded score, then chunk index, to fix it.
        pairs = [
            (round(float(s), 4), int(i)) for i, s in zip(ids[0], scores[0], strict=True) if s > 0
        ]
        ranking = [i for _, i in sorted(pairs, key=lambda p: (-p[0], p[1]))]
        return ranking, set(ranking)

    def _embeddings(self, queries: list[str]) -> tuple[list[int], np.ndarray]:
        from app.rag.index import embed

        q = embed(list(dict.fromkeys(queries)), self.model)
        cosine = (self.vectors.astype(np.float64) @ np.asarray(q, dtype=np.float64).T).max(axis=1)
        # float64, rounded to 3 decimals, chunk index as tie-break: float noise between CPUs
        # (arm64 vs x86, ~1e-7)
        # must not reorder near-equal neighbours, or a recorded run stops replaying.
        cosine = np.round(cosine, 3)
        order = np.lexsort((np.arange(len(cosine)), -cosine))
        return [int(i) for i in order[:CANDIDATES]], cosine
