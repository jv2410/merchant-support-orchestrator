"""LLM judge for the 10 challenge scenarios, plus agreement with manual labels.

  uv run python -m evals.judge                     # judge the latest e2e run (S01-S10)
  uv run python -m evals.judge --agreement FILE    # judge file vs evals/manual_labels.csv

The judge is set with JUDGE_PROVIDER and JUDGE_MODEL:
  gemini (default)  JUDGE_MODEL default gemini-3.8-flash, key from LLM_API_KEY. A stronger
                    model than the generator, but the same family, which the results file states.
  anthropic         JUDGE_MODEL default claude-sonnet-5-5, key from ANTHROPIC_API_KEY, called
                    through the official SDK (dev dependency) with structured output.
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
from app.llm.base import LLMResponse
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


DEFAULT_MODELS = {"gemini": "gemini-3.8-flash", "anthropic": "claude-sonnet-5-5"}


class AnthropicJudge:
    """Claude through the official SDK. The schema is enforced by structured output."""

    def __init__(self, api_key: str, model: str, sdk=None):
        if sdk is None:
            import anthropic

            sdk = anthropic.Anthropic(api_key=api_key, max_retries=4)
        self.sdk, self.model = sdk, model

    def complete(self, messages, *, agent, schema=None, tools=None) -> LLMResponse:
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        resp = self.sdk.messages.parse(
            model=self.model,
            max_tokens=4000,
            system=system,
            messages=[m for m in messages if m["role"] != "system"],
            output_format=schema,
            output_config={"effort": "medium"},
        )
        return LLMResponse(
            parsed=resp.parsed_output,
            model=self.model,
            input_tokens=resp.usage.input_tokens,
            output_tokens=resp.usage.output_tokens,
        )


def judge_client(provider: str, model: str):
    if provider == "anthropic":
        key = os.getenv("ANTHROPIC_API_KEY", "")
        if not key:
            sys.exit("Set ANTHROPIC_API_KEY to use the anthropic judge.")
        return AnthropicJudge(key, model)
    settings = load_settings()
    if not settings.providers:
        sys.exit("Set LLM_PROVIDER / LLM_API_KEY to run the judge.")
    return OpenAICompatClient([ProviderConfig(provider, settings.providers[0].api_key, model)])


PROTOCOLS = ("cited-excerpts", "passages", "passages+tools")


def _evidence(case: dict, evidence: dict | None, protocol: str) -> str:
    if protocol == "cited-excerpts":
        return f"Cited page excerpts:\n{_excerpts(case['sources'])}"
    found = evidence[case["id"]]
    text = "Retrieved passages given to the assistant:\n"
    text += "\n\n".join(found["passages"]) or "(none)"
    if protocol == "passages+tools":
        text += "\n\nTool results given to the assistant:\n"
        text += "\n\n".join(found["tools"]) or "(none)"
    return text


def judge(
    run_file: Path,
    client=None,
    provider: str = "",
    model: str = "",
    evidence: dict | None = None,
    protocol: str = "cited-excerpts",
) -> dict:
    provider = provider or os.getenv("JUDGE_PROVIDER", "gemini")
    model = model or os.getenv("JUDGE_MODEL") or DEFAULT_MODELS[provider]
    client = client or judge_client(provider, model)
    version, prompt = _prompt()
    data = json.loads(run_file.read_text())
    data = data["runs"][0] if "runs" in data else data  # pass^k file: judge its first run
    generator = data.get("provider") or ("gemini" if "gemini" in data["model"] else "")
    run = {c["id"]: c for c in data["cases"]}
    refs, questions = {}, {}
    for name in (
        "references.jsonl",
        "references_sealed.jsonl",
        "references_fresh.jsonl",
        "references_multiturn.jsonl",
    ):
        for line in (ROOT / "evals" / name).open(encoding="utf-8"):
            refs[json.loads(line)["id"]] = json.loads(line)
    for name in ("dataset.jsonl", "sealed_test.jsonl", "fresh_set.jsonl", "multiturn_set.jsonl"):
        for line in (ROOT / "evals" / name).open(encoding="utf-8"):
            questions[json.loads(line)["id"]] = json.loads(line)["message"]
    # the 10 challenge scenarios, or every case of a sealed, fresh or multi-turn run
    ids = [i for i in run if i in refs and (i in SCENARIOS or i[0] in "TF" or i.startswith("MT"))]
    rows = []
    for sid in ids:
        case, ref = run[sid], refs[sid]
        user = (
            f"Question: {questions[sid]}\n\nReference answer: {ref['reference']}\n"
            f"Key facts: {'; '.join(ref['key_facts'])}\n\nAssistant answer:\n{case['answer']}"
            f"\n\n{_evidence(case, evidence, protocol)}"
        )
        resp = client.complete(
            [{"role": "system", "content": prompt}, {"role": "user", "content": user}],
            agent="judge",
            schema=Grade,
        )
        grade = resp.parsed
        tokens = {"input_tokens": resp.input_tokens, "output_tokens": resp.output_tokens}
        rows.append({"id": sid, **grade.model_dump(), **tokens})
        print(
            f"{sid} correctness={grade.correctness} groundedness={grade.groundedness} "
            f"| {grade.reason}",
            flush=True,
        )
    mean = lambda k: round(sum(r[k] for r in rows) / len(rows), 2)  # noqa: E731
    return {
        "run_at": datetime.now().isoformat(timespec="seconds"),
        "judged_run": run_file.name,
        "judge_provider": provider,
        "judge_model": model,
        "judge_prompt": version,
        "evidence_protocol": protocol,
        "generator_model": data["model"],
        "same_family_as_generator": provider == generator,
        "input_tokens": sum(r["input_tokens"] for r in rows),
        "output_tokens": sum(r["output_tokens"] for r in rows),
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
    ap.add_argument("--evidence", default="", help="evidence file from evals.judge_evidence")
    ap.add_argument("--protocol", default="cited-excerpts", choices=PROTOCOLS)
    args = ap.parse_args()
    if args.agreement:
        agreement(Path(args.agreement))
        return
    runs = sorted((ROOT / "evals/results").glob("e2e-run*.json"))
    evidence = json.loads(Path(args.evidence).read_text()) if args.evidence else None
    if args.protocol != "cited-excerpts" and evidence is None:
        sys.exit("--protocol passages or passages+tools needs --evidence FILE")
    result = judge(
        Path(args.run) if args.run else runs[-1], evidence=evidence, protocol=args.protocol
    )
    name = f"judge-{result['judged_run'].removesuffix('.json')}"
    legacy = (result["judge_model"], args.protocol, result["judge_prompt"]) == (
        DEFAULT_MODELS["gemini"],
        "cited-excerpts",
        "judge-v1",
    )
    if not legacy:  # the first gemini judge files keep their names; nothing is overwritten
        name += f"-by-{result['judge_model']}"
        if args.protocol != "cited-excerpts":
            name += f"-{args.protocol.replace('+', '-')}"
        if result["judge_prompt"] != "judge-v1":
            name += f"-cited-{result['judge_prompt']}" if args.protocol == "cited-excerpts" else ""
        name += f"-{result['run_at'][:10]}"
    out = ROOT / f"evals/results/{name}.json"
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False))
    print(
        f"mean correctness {result['mean_correctness']} · groundedness "
        f"{result['mean_groundedness']}\nsaved {out}"
    )


if __name__ == "__main__":
    main()
