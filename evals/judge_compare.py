"""Agreement between two LLM judges, scenario by scenario, and between judges and the
manual labels (evals/manual_labels.csv, written blind for the answers of eval run 3).

  uv run python -m evals.judge_compare A.json B.json   # judge A vs judge B on the same run
  make agreement                                       # run-3 judges (judge-v2) vs the human labels
"""

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KEYS = ("correctness", "groundedness")
CALIBRATED_PROMPT = "judge-v2"  # run 3 judged with it on cited page excerpts (no recording)


def scores(judge_file: Path) -> dict[str, dict]:
    return {r["id"]: r for r in json.loads(judge_file.read_text())["scenarios"]}


def stats(pairs: list[tuple[int, int]]) -> dict:
    diffs = [abs(a - b) for a, b in pairs]
    n = len(diffs)
    return {
        "n": n,
        "exact": round(sum(d == 0 for d in diffs) / n, 2),
        "within_1": round(sum(d <= 1 for d in diffs) / n, 2),
        "mae": round(sum(diffs) / n, 2),
    }


def compare(a_file: Path, b_file: Path) -> dict:
    a, b = scores(a_file), scores(b_file)
    ids = sorted(a.keys() & b.keys())
    rows = [
        {"id": i, **{f"{k}_a": a[i][k] for k in KEYS}, **{f"{k}_b": b[i][k] for k in KEYS}}
        for i in ids
    ]
    return {
        "a": a_file.name,
        "b": b_file.name,
        **{k: stats([(a[i][k], b[i][k]) for i in ids]) for k in KEYS},
        "scenarios": rows,
    }


def human_labels() -> dict[str, dict]:
    rows = csv.DictReader((ROOT / "evals/manual_labels.csv").open(encoding="utf-8"))
    return {r["id"]: r for r in rows if r["correctness"].strip() and r["groundedness"].strip()}


def against_humans(judge_file: Path, labels: dict[str, dict]) -> dict:
    judged = scores(judge_file)
    ids = sorted(judged.keys() & labels.keys())
    return {k: stats([(judged[i][k], int(labels[i][k])) for i in ids]) for k in KEYS}


def main() -> None:
    if len(sys.argv) == 3:
        print(json.dumps(compare(Path(sys.argv[1]), Path(sys.argv[2])), indent=2))
        return
    labels = human_labels()
    if not labels:
        sys.exit("evals/manual_labels.csv has no labels yet: fill it blind (evals/LABELING.md).")
    for judge_file in sorted((ROOT / "evals/results").glob("judge-e2e-run3-*.json")):
        if json.loads(judge_file.read_text()).get("judge_prompt") != CALIBRATED_PROMPT:
            continue  # older judge prompts are history
        print(judge_file.name, json.dumps(against_humans(judge_file, labels)))


if __name__ == "__main__":
    main()
