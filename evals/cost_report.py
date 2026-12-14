"""Measured tokens, cost and latency per question of a recorded run.

Tokens come from the cassette (what the provider reported); prices are the official
Standard-tier USD per 1M tokens (Gemini: https://aistudio.google.com/docs/pricing; Claude:
Anthropic API pricing; both read 2026-12-14). Judge files carry the tokens each judge used.

Usage: uv run python -m evals.cost_report pass3v4 [pass3v4-flash38 ...]
       uv run python -m evals.cost_report --judge evals/results/judge-....json [...]
"""

import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRICES = {  # model: (input, output) USD per 1M tokens, paid tier
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-3.8-flash": (0.75, 3.75),  # through 2026-12-31; 1.50 / 7.50 from 2027-01-01
    "gemini-4-hydrogen": (1.50, 7.50),  # Standard tier; free tier available
    "claude-sonnet-5-5": (2.00, 10.00),
}


def judge_report(path: Path) -> dict:
    data = json.loads(path.read_text())
    price_in, price_out = PRICES[data["judge_model"]]
    cost = (data["input_tokens"] * price_in + data["output_tokens"] * price_out) / 1e6
    answers = len(data["scenarios"])
    return {
        "judge_file": path.name,
        "judge_model": data["judge_model"],
        "answers_judged": answers,
        "input_tokens": data["input_tokens"],
        "output_tokens": data["output_tokens"],
        "usd_total": round(cost, 4),
        "usd_per_judged_answer": round(cost / answers, 5),
    }


def report(name: str) -> dict:
    calls = [
        json.loads(line)["response"] for line in (ROOT / f"evals/recordings/{name}.jsonl").open()
    ]
    calls = [c for c in calls if isinstance(c, dict) and "input_tokens" in c]
    meta = json.loads((ROOT / f"evals/recordings/{name}.meta.json").read_text())
    model = meta["model"]
    # exact name: a glob on e2e-{name}-* also matches e2e-{name}-flash38-… and picked the wrong run
    run = json.loads((ROOT / f"evals/results/e2e-{name}-{model}.json").read_text())
    price_in, price_out = next(v for k, v in PRICES.items() if model.startswith(k))
    tin = sum(c["input_tokens"] or 0 for c in calls)
    tout = sum(c["output_tokens"] or 0 for c in calls)
    lat = sorted(c["latency_ms"] for r in run["runs"] for c in r["cases"])
    questions = len(lat)
    cost = (tin * price_in + tout * price_out) / 1e6
    return {
        "recording": name,
        "model": model,
        "questions": questions,
        "llm_calls": len(calls),
        "input_tokens": tin,
        "output_tokens": tout,
        "usd_per_question_paid_tier": round(cost / questions, 5),
        **{k: v for k, v in run.items() if k.startswith("pass_hat_")},  # pass^3 or pass^5
        "p50_ms": int(statistics.median(lat)),
        "p95_ms": lat[int(0.95 * (len(lat) - 1))],
    }


if __name__ == "__main__":
    if sys.argv[1:2] == ["--judge"]:
        for path in sys.argv[2:]:
            print(json.dumps(judge_report(Path(path))))
    else:
        for name in sys.argv[1:]:
            print(json.dumps(report(name)))
