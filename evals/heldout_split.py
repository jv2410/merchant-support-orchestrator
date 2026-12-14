"""Splits the held-out retrieval result into two groups, by a fixed rule:
'page term' if the query contains a word (3+ letters) from an expected URL's slug,
'merchant wording' otherwise. Queries that name the page are easier; reporting both
groups keeps the number honest.

Usage: uv run python -m evals.heldout_split evals/results/retrieval-heldout-2026-12-14.json
"""

import json
import sys
from pathlib import Path

from app.rag.text import tokenize

ROOT = Path(__file__).resolve().parents[1]


def group(query: str, urls: list[str]) -> str:
    def words(text: str) -> set[str]:
        return {w for w in tokenize(text.replace("-", " ").replace("/", " ")) if len(w) >= 3}

    slug_words = set().union(*(words(u.rsplit("/br/", 1)[-1]) for u in urls))
    return "page term" if words(query) & slug_words else "merchant wording"


def main() -> None:
    result = json.loads(Path(sys.argv[1]).read_text())
    cases = {
        json.loads(line)["id"]: json.loads(line)
        for line in (ROOT / "evals/retrieval_heldout.jsonl").open(encoding="utf-8")
    }
    groups: dict[str, list] = {}
    for row in result["cases"]:
        case = cases[row["id"]]
        groups.setdefault(group(case["query"], case["urls_any"]), []).append(row)
    for name, rows in sorted(groups.items()):
        hits = sum(r["rank"] is not None for r in rows)
        mrr = sum(1 / r["rank"] for r in rows if r["rank"]) / len(rows)
        print(
            f"{name}: n={len(rows)} recall@5={hits / len(rows):.2f} MRR={mrr:.3f} "
            f"ids={[r['id'] for r in rows]}"
        )


if __name__ == "__main__":
    main()
