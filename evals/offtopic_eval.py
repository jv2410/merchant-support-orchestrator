"""False-positive rate of retrieval on off-topic queries: a query unrelated to Getnet
should return no passage (no BM25 hit and cosine below the threshold). Measurement only.

Usage: uv run python -m evals.offtopic_eval [--save]
"""

import json
import sys
from datetime import date
from pathlib import Path

from app.rag.retrieve import Retriever

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    cases = [json.loads(line) for line in (ROOT / "evals/retrieval_offtopic.jsonl").open()]
    retriever = Retriever(str(ROOT / "data/index"))
    rows = []
    for c in cases:
        hits = retriever.search(c["query"])
        rows.append(
            {
                "id": c["id"],
                "query": c["query"],
                "passages": len(hits),
                "top": [p.url for p in hits[:2]],
            }
        )
    fp = sum(r["passages"] > 0 for r in rows)
    result = {
        "query_source": "glossary (degraded path)",
        "n": len(rows),
        "false_positive_rate": round(fp / len(rows), 3),
        "cases": rows,
    }
    print(f"off-topic false positives: {fp}/{len(rows)}")
    for r in rows:
        print(f"  {r['id']} passages={r['passages']} top={[u.split('/br/')[-1] for u in r['top']]}")
    if "--save" in sys.argv:
        out = ROOT / f"evals/results/retrieval-offtopic-{date.today()}.json"
        out.write_text(json.dumps(result, indent=2, ensure_ascii=False))
        print(f"saved {out}")


if __name__ == "__main__":
    main()
