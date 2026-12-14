"""Agreement between two LLM judges, scenario by scenario, and between the judges and the
human labels of pass3v4 run 1 (evals/manual_labels_pass3v4.csv: AI-drafted pre-fill reviewed
and corrected by the author; single labeller, not blind).

  uv run python -m evals.judge_compare A.json B.json   # judge A vs judge B on the same run
  make agreement                                       # both judges of pass3v4 run 1 vs humans
"""

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KEYS = ("correctness", "groundedness")
LABELS = ROOT / "evals/manual_labels_pass3v4.csv"
JUDGES = [  # the same answers (pass3v4 run 1), judge prompt judge-v2, passages + tool results
    ROOT
    / "evals/results"
    / f"judge-e2e-pass3v4-gemini-3.5-flash-lite-by-{m}-passages-tools-2026-12-14.json"
    for m in ("claude-sonnet-5-5", "gemini-3.8-flash")
]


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


def human_labels(path: Path = LABELS) -> dict[str, dict]:
    rows = csv.DictReader(path.open(encoding="utf-8"))
    return {r["id"]: r for r in rows if r["correctness"].strip() and r["groundedness"].strip()}


def against_humans(judge_file: Path, labels: dict[str, dict]) -> dict:
    judged = scores(judge_file)
    ids = sorted(judged.keys() & labels.keys())
    return {k: stats([(judged[i][k], int(labels[i][k])) for i in ids]) for k in KEYS}


BLIND_JUDGES = {  # judge name -> judge files of the answers the blind labels refer to
    judge: [
        ROOT / "evals/results" / f"judge-e2e-{run}-by-{judge}-passages-tools-2026-12-14.json"
        for run in ("pass3v6-gemini-3.5-flash-lite", "sealed3-gemini-3.5-flash-lite")
    ]
    for judge in ("claude-sonnet-5-5", "gemini-3.8-flash")
}


def blind_agreement(labels_file: Path) -> dict:
    """Blind human labels for pass3v6 run 1 (S01-S10) and sealed3 (T01-T10) against both
    judges of the same answers (judge-v2, passages + tool results)."""
    labels = human_labels(labels_file)
    result = {"labels": labels_file.name, "n_labelled": len(labels), "judges": {}}
    for judge, files in BLIND_JUDGES.items():
        judged = {i: r for f in files for i, r in scores(f).items()}
        ids = sorted(judged.keys() & labels.keys())
        apart = [
            {
                "id": i,
                **{f"{k}_human": int(labels[i][k]) for k in KEYS},
                **{f"{k}_judge": judged[i][k] for k in KEYS},
            }
            for i in ids
            if any(abs(judged[i][k] - int(labels[i][k])) > 1 for k in KEYS)
        ]
        result["judges"][judge] = {
            **{k: stats([(judged[i][k], int(labels[i][k])) for i in ids]) for k in KEYS},
            "more_than_1_apart": apart,
        }
    return result


def main() -> None:
    if len(sys.argv) == 3 and sys.argv[1] == "--blind":
        result = blind_agreement(Path(sys.argv[2]))
        out = ROOT / "evals/results/agreement-blind-human-vs-judges-pass3v6-sealed3.json"
        out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
        print(json.dumps(result, indent=2, ensure_ascii=False), f"\nsaved {out}")
        return
    if len(sys.argv) == 3:
        print(json.dumps(compare(Path(sys.argv[1]), Path(sys.argv[2])), indent=2))
        return
    labels = human_labels()
    if not labels:
        sys.exit(f"{LABELS.name} has no labels.")
    result = {
        "labels": LABELS.name,
        "n_labelled": len(labels),
        "judges": {f.name: against_humans(f, labels) for f in JUDGES},
    }
    out = ROOT / "evals/results/agreement-human-vs-judges-pass3v4-run1.json"
    out.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2), f"\nsaved {out}")


if __name__ == "__main__":
    main()
