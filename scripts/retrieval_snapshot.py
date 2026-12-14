"""Writes tests/fixtures/retrieval_snapshot.json: the top-5 chunk ids for a fixed set of
queries (dataset messages, held-out queries and the router rewrites stored in the
recordings), plus the model's raw vectors for those queries
(tests/fixtures/snapshot_query_vectors.npz). The test ranks again with the stored vectors,
so CI (Linux x86) proves the ranking code (BM25, fusion, tie-breaks) is machine-independent;
the embedding model itself is not, which is why recordings store query vectors too.

Usage: PYTHONPATH=. uv run python scripts/retrieval_snapshot.py
"""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def queries() -> list[list[str]]:
    out = []
    for line in (ROOT / "evals/dataset.jsonl").open(encoding="utf-8"):
        out.append([json.loads(line)["message"], ""])
    for line in (ROOT / "evals/retrieval_heldout.jsonl").open(encoding="utf-8"):
        out.append([json.loads(line)["query"], ""])
    for cassette in sorted((ROOT / "evals/recordings").glob("pass3v2*.jsonl")):
        for line in cassette.open(encoding="utf-8"):
            entry = json.loads(line)
            parsed = entry["response"].get("parsed") if entry["agent"] == "router" else None
            if parsed and parsed.get("search_query_pt"):
                out.append(["", parsed["search_query_pt"]])
    unique = []
    for q in out:
        if q not in unique:
            unique.append(q)
    return unique


def ranks(retriever, qs):
    result = []
    for query, query_pt in qs:
        hits = retriever.search(query or query_pt, query_pt)
        result.append(
            {"query": query, "query_pt": query_pt, "top": [f"{h.url}#{h.text[:40]}" for h in hits]}
        )
    return result


class StoredEmbedder:
    """Returns the stored raw model output for each text (same interface as fastembed)."""

    def __init__(self, vectors: dict):
        self.vectors = vectors

    def embed(self, texts):
        for t in texts:
            yield self.vectors[t]


VECTORS = ROOT / "tests/fixtures/snapshot_query_vectors.npz"


def load_embedder() -> StoredEmbedder:
    import numpy as np

    data = np.load(VECTORS)
    return StoredEmbedder(dict(zip(data["texts"].tolist(), data["vectors"], strict=True)))


if __name__ == "__main__":
    import numpy as np

    from app.rag.index import embedder
    from app.rag.retrieve import Retriever

    qs = queries()
    texts = list(dict.fromkeys(t for q, qp in qs for t in (q or qp, qp or "") if t))
    from app.rag.glossary import to_portuguese_query

    texts = list(dict.fromkeys(texts + [to_portuguese_query(q) for q, qp in qs if q and not qp]))
    raw = np.array(list(embedder().embed(texts)), dtype=np.float32)
    np.savez_compressed(VECTORS, texts=np.array(texts), vectors=raw)
    snap = ranks(Retriever(str(ROOT / "data/index"), model=load_embedder()), qs)
    path = ROOT / "tests/fixtures/retrieval_snapshot.json"
    path.write_text(json.dumps(snap, ensure_ascii=False, indent=1))
    print(f"{len(snap)} queries -> {path}")
