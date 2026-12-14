"""LLM judge for the 10 challenge scenarios, plus agreement with manual labels.

  uv run python -m evals.judge                     # judge the latest e2e run (S01-S10)
  uv run python -m evals.judge --agreement FILE    # judge file vs evals/manual_labels.csv

The judge model is set with JUDGE_MODEL (default gemini-3.8-flash: a different, stronger
model than the generator, but the same family, which the results file states).
"""

import argparse
import csv
import json
import os
import sys
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, Field

from app.config import ProviderConfig, load_settings
from app.llm.openai_compat import OpenAICompatClient

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = [f"S{i:02d}" for i in range(1, 11)]


class Grade(BaseModel):
    correctness: int = Field(ge=1, le=5)
    groundedness: int = Field(ge=1, le=5)
    reason: str


def _prompt() -> tuple[str, str]:
    raw = (ROOT / "evals/judge.md").read_text(encoding="utf-8")
    _, header, body = raw.split("---", 2)
    return header.split("version:")[1].strip(), body.strip()


def _excerpts(urls: list[str], chars: int = 1500) -> str:
    pages = {}
    for line in (ROOT / "data/raw/pages.jsonl").open(encoding="utf-8"):
        page = json.loads(line)
        pages[page["url"]] = page["text"]
    return "\n\n".join(f"({u})\n{pages.get(u, '')[:chars]}" for u in urls) or "(no pages cited)"


def judge(run_file: Path) -> dict:
    settings = load_settings()
    if not settings.providers:
        sys.exit("Set LLM_PROVIDER / LLM_API_KEY to run the judge.")
    base = settings.providers[0]
    model = os.getenv("JUDGE_MODEL", "gemini-3.8-flash")
    client = OpenAICompatClient([ProviderConfig(base.name, base.api_key, model)])
    version, prompt = _prompt()
    data = json.loads(run_file.read_text())
    data = data["runs"][0] if "runs" in data else data  # pass^k file: judge its first run
    run = {c["id"]: c for c in data["cases"]}
    refs = {
        json.loads(line)["id"]: json.loads(line)
        for line in (ROOT / "evals/references.jsonl").open(encoding="utf-8")
    }
    questions = {
        json.loads(line)["id"]: json.loads(line)["message"]
        for line in (ROOT / "evals/dataset.jsonl").open(encoding="utf-8")
    }
    rows = []
    for sid in SCENARIOS:
        case, ref = run[sid], refs[sid]
        user = (
            f"Question: {questions[sid]}\n\nReference answer: {ref['reference']}\n"
            f"Key facts: {'; '.join(ref['key_facts'])}\n\nAssistant answer:\n{case['answer']}"
            f"\n\nCited page excerpts:\n{_excerpts(case['sources'])}"
        )
        resp = client.complete(
            [{"role": "system", "content": prompt}, {"role": "user", "content": user}],
            agent="judge",
            schema=Grade,
        )
        grade = resp.parsed
        rows.append({"id": sid, **grade.model_dump()})
        print(
            f"{sid} correctness={grade.correctness} groundedness={grade.groundedness} "
            f"| {grade.reason}",
            flush=True,
        )
    mean = lambda k: round(sum(r[k] for r in rows) / len(rows), 2)  # noqa: E731
    return {
        "run_at": datetime.now().isoformat(timespec="seconds"),
        "judged_run": run_file.name,
        "judge_model": model,
        "judge_prompt": version,
        "same_family_as_generator": model.split("-")[0] == base.model.split("-")[0],
        "mean_correctness": mean("correctness"),
        "mean_groundedness": mean("groundedness"),
        "scenarios": rows,
    }


def agreement(judge_file: Path) -> None:
    judged = {r["id"]: r for r in json.loads(judge_file.read_text())["scenarios"]}
    labels = list(csv.DictReader((ROOT / "evals/manual_labels.csv").open(encoding="utf-8")))
    pairs = [(judged[row["id"]], row) for row in labels if row["correctness"].strip()]
    if not pairs:
        sys.exit("Fill correctness and groundedness in evals/manual_labels.csv first.")
    for key in ("correctness", "groundedness"):
        diffs = [abs(j[key] - int(h[key])) for j, h in pairs]
        exact = sum(d == 0 for d in diffs) / len(diffs)
        within1 = sum(d <= 1 for d in diffs) / len(diffs)
        mae = sum(diffs) / len(diffs)
        print(f"{key}: n={len(diffs)} exact={exact:.0%} within±1={within1:.0%} MAE={mae:.2f}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="")
    ap.add_argument("--agreement", default="")
    args = ap.parse_args()
    if args.agreement:
        agreement(Path(args.agreement))
        return
    runs = sorted((ROOT / "evals/results").glob("e2e-run*.json"))
    result = judge(Path(args.run) if args.run else runs[-1])
    out = ROOT / f"evals/results/judge-{result['judged_run'].removesuffix('.json')}.json"
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False))
    print(
        f"mean correctness {result['mean_correctness']} · groundedness "
        f"{result['mean_groundedness']}\nsaved {out}"
    )


if __name__ == "__main__":
    main()
