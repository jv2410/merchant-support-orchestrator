"""Measured tokens, cost and latency per question of a recorded run.

Tokens come from the cassette (what the provider reported); prices are the official
Standard-tier USD per 1M tokens (https://aistudio.google.com/docs/pricing, read 2026-12-14).

Usage: uv run python -m evals.cost_report pass3v2 [pass3v2-flash38 ...]
"""

import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRICES = {  # model: (input, output) USD per 1M tokens, paid tier
    "gemini-3.5-flash-lite": (0.30, 2.50),
    "gemini-3.8-flash": (0.75, 3.75),  # through 2026-12-31; 1.50 / 7.50 from 2027-01-01
}


def report(name: str) -> dict:
    calls = [
        json.loads(line)["response"] for line in (ROOT / f"evals/recordings/{name}.jsonl").open()
    ]
    calls = [c for c in calls if isinstance(c, dict) and "input_tokens" in c]
    meta = json.loads((ROOT / f"evals/recordings/{name}.meta.json").read_text())
    results = sorted((ROOT / "evals/results").glob(f"e2e-{name}-*.json"))
    run = json.loads(results[-1].read_text())
    model = meta["model"]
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
        "pass_hat_3": run["pass_hat_3"],
        "p50_ms": int(statistics.median(lat)),
        "p95_ms": lat[int(0.95 * (len(lat) - 1))],
    }


if __name__ == "__main__":
    for name in sys.argv[1:]:
        print(json.dumps(report(name)))
