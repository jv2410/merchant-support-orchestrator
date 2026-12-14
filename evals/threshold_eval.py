"""Would a relevance threshold separate Getnet questions from off-topic ones? Measurement only.

For the 20 held-out queries (legitimate, never used for tuning) and the 20 off-topic queries,
computes the best dense similarity (max cosine over all chunks, query and its Portuguese
rewrite) and the best raw BM25 score, then reports for each signal the threshold that would
drop every off-topic query and how many legitimate queries it would also drop. Offline: the
Portuguese rewrite comes from the glossary (degraded path), not from the router.

Usage: uv run python -m evals.threshold_eval [--save]
"""

import json
import sys
from datetime import date
from pathlib import Path

import numpy as np

from app.rag.glossary import to_portuguese_query
from app.rag.index import embed
from app.rag.retrieve import Retriever
from app.rag.text import tokenize

ROOT = Path(__file__).resolve().parents[1]


def signals(retriever: Retriever, query: str) -> dict:
    query_pt = to_portuguese_query(query)
    vectors = embed(list(dict.fromkeys([query, query_pt])), retriever.model)
    cosine = float((retriever.vectors.astype(np.float64) @ vectors.astype(np.float64).T).max())
    tokens = tokenize(query_pt)
    bm25 = 0.0
    if tokens:
        _, scores = retriever.bm25.retrieve([tokens], k=1, show_progress=False)
        bm25 = float(scores[0][0])
    return {"max_cosine": round(cosine, 4), "max_bm25": round(bm25, 4)}


def separation(legit: list[float], off: list[float]) -> dict:
    cut_all_off = max(off) + 1e-4  # smallest threshold that drops every off-topic query
    keep_all_legit = min(legit)  # largest threshold that keeps every legitimate query
    return {
        "legit_min": round(min(legit), 4),
        "legit_median": round(float(np.median(legit)), 4),
        "offtopic_max": round(max(off), 4),
        "offtopic_median": round(float(np.median(off)), 4),
        "separable": min(legit) > max(off),
        "threshold_dropping_all_offtopic": round(cut_all_off, 4),
        "legit_dropped_at_that_threshold": sum(v < cut_all_off for v in legit),
        "offtopic_kept_if_no_legit_dropped": sum(v >= keep_all_legit for v in off),
    }


def main() -> None:
    retriever = Retriever(str(ROOT / "data/index"))
    load = lambda name: [json.loads(line) for line in (ROOT / "evals" / name).open()]  # noqa: E731
    legit = [{**c, **signals(retriever, c["query"])} for c in load("retrieval_heldout.jsonl")]
    off = [{**c, **signals(retriever, c["query"])} for c in load("retrieval_offtopic.jsonl")]
    result = {
        "query_source": "glossary (degraded path)",
        "n_legit": len(legit),
        "n_offtopic": len(off),
        "dense": separation([c["max_cosine"] for c in legit], [c["max_cosine"] for c in off]),
        "bm25": separation([c["max_bm25"] for c in legit], [c["max_bm25"] for c in off]),
        "legit": [{k: c[k] for k in ("id", "max_cosine", "max_bm25")} for c in legit],
        "offtopic": [{k: c[k] for k in ("id", "query", "max_cosine", "max_bm25")} for c in off],
    }
    print(json.dumps({k: result[k] for k in ("n_legit", "n_offtopic", "dense", "bm25")}, indent=2))
    if "--save" in sys.argv:
        out = ROOT / f"evals/results/relevance-threshold-{date.today()}.json"
        out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
        print(f"saved {out}")


if __name__ == "__main__":
    main()
