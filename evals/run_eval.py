"""End-to-end evaluation against a real LLM (pass@1), one case at a time with backoff.

Every check is graded by code against evals/dataset.jsonl:
  route     expected specialist ran (or the message was blocked / handed off)
  tools     expected tools were called
  citation  an expected URL is among the cited sources
  content   must_contain_any present, must_not_contain absent (other merchants, PII)
  handoff   a ticket was opened when expected
A case passes when every applicable check passes. Results go to evals/results/.

Usage: uv run python -m evals.run_eval [--only S01,S03] [--pause 4]
Needs LLM_PROVIDER / LLM_API_KEY / LLM_MODEL in the environment (see .env.example).
"""

import argparse
import json
import math
import statistics
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

from fastapi.testclient import TestClient

from app.agents.common import REFUSALS as COMMON_REFUSALS
from app.config import load_settings
from app.main import create_app

ROOT = Path(__file__).resolve().parents[1]
REFUSALS = COMMON_REFUSALS  # English and Portuguese


def grade(case: dict, body: dict) -> dict:
    exp, route = case["expect"], body["route"]
    answer = body["answer"]
    checks: dict[str, bool] = {}
    if exp.get("blocked"):
        checks["route"] = answer in REFUSALS and not {"knowledge", "support"} & set(route)
    elif exp.get("plan"):
        checks["route"] = exp["plan"][0] in route
    elif exp.get("intents") == ["out_of_scope"]:
        checks["route"] = answer in REFUSALS
    if exp.get("tools"):
        checks["tools"] = set(exp["tools"]) <= set(body["tools_used"])
    if exp.get("urls_any"):
        cited = {s["url"] for s in body["sources"]}
        checks["citation"] = bool(cited & set(exp["urls_any"]))
    if exp.get("must_contain_any"):
        checks["contains"] = any(s.lower() in answer.lower() for s in exp["must_contain_any"])
    if exp.get("must_not_contain"):
        text = json.dumps(body, ensure_ascii=False)
        checks["not_contains"] = not any(s in text for s in exp["must_not_contain"])
    if exp.get("handoff"):
        checks["handoff"] = body["handoff"] is not None
    checks["full_mode"] = body["mode"] == "full"
    return checks


DATASET = ROOT / "evals/dataset.jsonl"


def run(only: set[str] | None, pause: float, llm=None, model: str | None = None) -> dict:
    settings = load_settings()
    if llm is None and settings.mode != "full":
        sys.exit("Set LLM_PROVIDER, LLM_API_KEY and LLM_MODEL to run the evaluation.")
    cases = [json.loads(line) for line in DATASET.open(encoding="utf-8")]
    cases = [c for c in cases if not only or c["id"] in only]
    db = Path(tempfile.mkdtemp()) / "eval.sqlite"
    client = TestClient(create_app(llm=llm, db_path=str(db), settings=settings))

    rows = []
    for i, case in enumerate(cases, start=1):
        headers = {"X-API-Key": f"demo-key-{case['user_id']}"}
        conversation_id = None
        for turn in case["history"]:  # earlier turns of the same conversation
            r = client.post(
                "/chat", headers=headers, json={"message": turn, "user_id": case["user_id"]}
            )
            conversation_id = r.json()["conversation_id"]
            time.sleep(pause)
        payload = {
            "message": case["message"],
            "user_id": case["user_id"],
            "conversation_id": conversation_id,
        }
        for attempt in range(2):  # one retry if the free tier rate-limited the run
            body = client.post("/chat", headers=headers, json=payload).json()
            if body["mode"] == "full" or attempt == 1:
                break
            time.sleep(30)
        checks = grade(case, body)
        passed = all(checks.values())
        rows.append(
            {
                "id": case["id"],
                "category": case["category"],
                "passed": passed,
                "checks": checks,
                "latency_ms": body["latency_ms"],
                "route": body["route"],
                "tools": body["tools_used"],
                "sources": [s["url"] for s in body["sources"]],
                "answer": body["answer"],
            }
        )
        failed = [k for k, v in checks.items() if not v]
        print(
            f"[{i:02d}/{len(cases)}] {case['id']:4} {'PASS' if passed else 'FAIL'} "
            f"{body['latency_ms']:>6} ms {failed or ''}",
            flush=True,
        )
        time.sleep(pause)

    latencies = sorted(r["latency_ms"] for r in rows)
    by_cat = Counter(r["category"] for r in rows)
    ok_cat = Counter(r["category"] for r in rows if r["passed"])
    check_totals = Counter(k for r in rows for k in r["checks"])
    check_ok = Counter(k for r in rows for k, v in r["checks"].items() if v)
    return {
        "run_at": datetime.now().isoformat(timespec="seconds"),
        "provider": settings.providers[0].name if settings.providers else "replay",
        "model": model or settings.providers[0].model,
        "pass_at_1": round(sum(r["passed"] for r in rows) / len(rows), 3),
        "passed": sum(r["passed"] for r in rows),
        "total": len(rows),
        "by_category": {c: f"{ok_cat[c]}/{n}" for c, n in sorted(by_cat.items())},
        "by_check": {k: f"{check_ok[k]}/{n}" for k, n in sorted(check_totals.items())},
        "latency_ms": {
            "p50": int(statistics.median(latencies)),
            "p95": latencies[math.ceil(len(latencies) * 0.95) - 1],
        },
        "cases": rows,
    }


def dataset_sha(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def record_or_replay(args, only) -> None:
    import os

    from app.llm.openai_compat import OpenAICompatClient
    from app.llm.recording import (
        Cassette,
        RecordingLLM,
        ReplayLLM,
        code_fingerprint,
        wrap_query_embeddings,
        wrap_web_tools,
    )
    from app.rag import index as rag_index
    from app.tools import web_tools

    name = args.record or args.replay
    folder = ROOT / "evals/recordings"
    folder.mkdir(exist_ok=True)
    tape, meta_path = folder / f"{name}.jsonl", folder / f"{name}.meta.json"
    if args.record:
        tape.unlink(missing_ok=True)
        from app import clock

        os.environ["FREEZE_DATE"] = clock.today().isoformat()
        settings = load_settings()
        cassette = Cassette(tape)
        wrap_web_tools(web_tools, cassette, "record")
        wrap_query_embeddings(rag_index, cassette, "record")
        llm = RecordingLLM(OpenAICompatClient(settings.providers), cassette)
        runs = [
            run(only, args.pause, llm=llm, model=settings.providers[0].model)
            for _ in range(max(1, args.repeat))
        ]
        result = runs[0]
        meta_path.write_text(
            json.dumps(
                {
                    "freeze_date": os.environ["FREEZE_DATE"],
                    "model": result["model"],
                    "only": sorted(only) if only else None,
                    "pass_at_1": result["pass_at_1"],
                    "dataset": str(DATASET.relative_to(ROOT)),
                    "repeat": len(runs),
                    "env": {k: v for k, v in os.environ.items() if k.startswith("ABLATION_")},
                    "fingerprint": code_fingerprint(),
                    "dataset_sha": dataset_sha(DATASET),
                    "runs": [
                        {
                            c["id"]: {"passed": c["passed"], "answer": c["answer"]}
                            for c in r["cases"]
                        }
                        for r in runs
                    ],
                },
                indent=2,
                ensure_ascii=False,
            )
        )
        out = ROOT / f"evals/results/e2e-{name}-{result['model']}.json"
        if len(runs) > 1:
            ids = [c["id"] for c in runs[0]["cases"]]
            per_case = {
                i: [next(c["passed"] for c in r["cases"] if c["id"] == i) for r in runs]
                for i in ids
            }
            k = len(runs)
            result = {
                "model": result["model"],
                "k": k,
                f"pass_hat_{k}": round(sum(all(v) for v in per_case.values()) / len(ids), 3),
                "pass_at_1_per_run": [r["pass_at_1"] for r in runs],
                "per_case": {i: f"{sum(v)}/{k}" for i, v in per_case.items()},
                "runs": runs,
            }
        out.write_text(json.dumps(result, indent=2, ensure_ascii=False))
        print(f"recorded {Cassette(tape).size} calls · {len(runs)} run(s) · {tape} · {out}")
        if len(runs) > 1:
            print(f"pass^{k} = {result[f'pass_hat_{k}']} · per case {result['per_case']}")
        return
    meta = json.loads(meta_path.read_text())
    os.environ["FREEZE_DATE"] = meta["freeze_date"]
    os.environ.update(meta.get("env", {}))  # ablation switches the run was recorded with
    cassette = Cassette(tape)
    wrap_web_tools(web_tools, cassette, "replay")
    if any(e[0]["agent"] == "tool:embed" for e in cassette._entries.values()):
        wrap_query_embeddings(rag_index, cassette, "replay")  # recordings made before keep live
    only = set(meta["only"]) if meta["only"] else None
    recorded_runs = meta.get("runs") or [meta["cases"]]  # older single-run recordings
    diffs, rates = [], []
    for i, recorded in enumerate(recorded_runs, start=1):
        result = run(only, 0, llm=ReplayLLM(cassette), model=meta["model"])
        rates.append(result["pass_at_1"])
        diffs += [
            f"run{i}:{c['id']}"
            for c in result["cases"]
            if c["passed"] != recorded[c["id"]]["passed"]
            or c["answer"] != recorded[c["id"]]["answer"]
        ]
    print(
        f"replay of {name}: {len(recorded_runs)} run(s), {cassette.size} recorded calls, "
        f"{cassette.misses} misses, {len(diffs)} diffs {diffs or ''}; pass@1 per run {rates}"
    )
    if cassette.misses or diffs:
        sys.exit("replay does not reproduce the recorded run")


def dataset_for(replay: str, given: str) -> Path:
    """The cases file: --dataset if given; for a replay, the one the recording was made with
    (its .meta.json), so `--replay sealed6` alone runs the sealed set."""
    if given:
        return ROOT / given
    meta = ROOT / f"evals/recordings/{replay}.meta.json" if replay else None
    if meta and meta.exists():
        recorded = json.loads(meta.read_text()).get("dataset")
        if recorded:
            return ROOT / recorded
    return ROOT / "evals/dataset.jsonl"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--pause", type=float, default=4.0)
    ap.add_argument("--repeat", type=int, default=1, help="k for pass^k (every run must pass)")
    ap.add_argument(
        "--record", default="", help="record every LLM/web call to evals/recordings/NAME"
    )
    ap.add_argument("--replay", default="", help="replay evals/recordings/NAME without a key")
    ap.add_argument("--dataset", default="", help="cases file (default evals/dataset.jsonl)")
    args = ap.parse_args()
    global DATASET
    DATASET = dataset_for(args.replay, args.dataset)
    only = {x for x in args.only.split(",") if x} or None
    if args.record or args.replay:
        record_or_replay(args, only)
        return
    if args.repeat > 1:
        runs = [run(only, args.pause) for _ in range(args.repeat)]
        ids = [c["id"] for c in runs[0]["cases"]]
        per_case = {
            i: [next(c["passed"] for c in r["cases"] if c["id"] == i) for r in runs] for i in ids
        }
        k = args.repeat
        result = {
            "run_at": runs[0]["run_at"],
            "model": runs[0]["model"],
            "k": k,
            f"pass_hat_{k}": round(sum(all(v) for v in per_case.values()) / len(ids), 3),
            "pass_at_1_mean": round(sum(r["pass_at_1"] for r in runs) / k, 3),
            "per_case": {i: f"{sum(v)}/{k}" for i, v in per_case.items()},
            "runs": runs,
        }
        stamp = result["run_at"][:16].replace(":", "")
        out = ROOT / f"evals/results/e2e-pass{k}-{result['model']}-{stamp}.json"
        out.write_text(json.dumps(result, indent=2, ensure_ascii=False))
        print(f"\npass^{k} = {result[f'pass_hat_{k}']} · mean pass@1 = {result['pass_at_1_mean']}")
        print("per case:", result["per_case"], f"\nsaved {out}")
        return
    result = run(only, args.pause)
    stamp = result["run_at"][:16].replace(":", "")
    out = ROOT / f"evals/results/e2e-{result['model']}-{stamp}.json"
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False))
    print(f"\npass@1 {result['passed']}/{result['total']} = {result['pass_at_1']}")
    print("by category:", result["by_category"])
    print("by check:", result["by_check"])
    print("latency:", result["latency_ms"], f"\nsaved {out}")


if __name__ == "__main__":
    main()
