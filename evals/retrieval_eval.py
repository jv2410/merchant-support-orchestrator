"""Retrieval quality on the eval set: recall@5 and MRR of the expected URLs.

Offline and deterministic. The Portuguese query comes from the glossary here
(the degraded-mode path); the full system uses the router's `search_query_pt`.
Usage: uv run python -m evals.retrieval_eval [--heldout] [--router] [--save]
(--router calls the real router, so it needs an LLM key)
"""

import json
import sys
from datetime import date
from pathlib import Path

from app.rag.retrieve import Retriever

ROOT = Path(__file__).resolve().parents[1]


def router_rewrite():
    """Portuguese query from the real router (full mode), instead of the glossary."""
    from app.agents.common import Deps
    from app.agents.router import route
    from app.config import load_settings
    from app.llm.openai_compat import OpenAICompatClient

    deps = Deps(llm=OpenAICompatClient(load_settings().providers), retriever=None, db_path="")
    return lambda q: route({"message_masked": q}, deps)["decision"].search_query_pt


def evaluate(retriever: Retriever, cases: list[dict], k: int = 5, rewrite=None) -> dict:
    rows, hits, rr = [], 0, 0.0
    for c in cases:
        query = c.get("query") or c["expect"].get("retrieval_query") or c["message"]
        expected = set(c.get("urls_any") or c["expect"]["urls_any"])
        query_pt = rewrite(query) if rewrite else ""
        urls = [p.url for p in retriever.search(query, query_pt, k=k)]
        rank = next((i + 1 for i, u in enumerate(urls) if u in expected), None)
        hits += rank is not None
        rr += 1 / rank if rank else 0
        rows.append({"id": c["id"], "rank": rank, "top": urls[:3], "query_pt": query_pt})
    n = len(cases)
    return {"recall_at_5": round(hits / n, 3), "mrr": round(rr / n, 3), "n": n, "cases": rows}


def main() -> None:
    heldout = "--heldout" in sys.argv
    if heldout:  # 20 queries never used for tuning, expected URLs chosen before each run
        source = ROOT / "evals/retrieval_heldout.jsonl"
        cases = [json.loads(line) for line in source.open(encoding="utf-8")]
    else:
        cases = [json.loads(line) for line in (ROOT / "evals/dataset.jsonl").open(encoding="utf-8")]
        cases = [c for c in cases if c["expect"].get("urls_any")]
    use_router = "--router" in sys.argv
    result = evaluate(
        Retriever(str(ROOT / "data/index")), cases, rewrite=router_rewrite() if use_router else None
    )
    result["query_source"] = "router (full mode)" if use_router else "glossary (degraded path)"
    print(f"recall@5={result['recall_at_5']}  MRR={result['mrr']}  n={result['n']}")
    for row in result["cases"]:
        if row["rank"] != 1:
            top = [u.split("/br/")[-1] for u in row["top"]]
            print(f"  {row['id']}: rank={row['rank']} top={top}")
    if "--save" in sys.argv:
        name = ("retrieval-heldout" if heldout else "retrieval") + ("-router" if use_router else "")
        out = ROOT / f"evals/results/{name}-{date.today()}.json"
        out.write_text(json.dumps(result, indent=2, ensure_ascii=False))
        print(f"saved {out}")


if __name__ == "__main__":
    main()
