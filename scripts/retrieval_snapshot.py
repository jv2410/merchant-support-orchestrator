"""Writes tests/fixtures/retrieval_snapshot.json: the top-5 chunk ids for a fixed set of
queries (dataset messages, held-out queries and the router rewrites stored in the
recordings). The test compares a fresh run against it, so CI (Linux x86) proves it ranks
exactly like the machine that recorded.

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
        result.append({"query": query, "query_pt": query_pt,
                       "top": [f"{h.url}#{h.text[:40]}" for h in hits]})
    return result


if __name__ == "__main__":
    from app.rag.retrieve import Retriever

    qs = queries()
    snap = ranks(Retriever(str(ROOT / "data/index")), qs)
    path = ROOT / "tests/fixtures/retrieval_snapshot.json"
    path.write_text(json.dumps(snap, ensure_ascii=False, indent=1))
    print(f"{len(snap)} queries -> {path}")
