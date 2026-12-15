"""The README's and docs/' headline numbers and replay commands must match the files they cite."""

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DOCS = [  # the timeline is generated from commit messages, not written claims
    ROOT / "README.md",
    *sorted(p for p in (ROOT / "docs").glob("*.md") if p.name != "sdd-timeline.md"),
]
README = "\n".join(p.read_text(encoding="utf-8") for p in DOCS)
RESULTS = ROOT / "evals/results"


def _result(name: str) -> dict:
    return json.loads((RESULTS / name).read_text(encoding="utf-8"))


def _ci_recording() -> str:
    ci = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    return re.search(r"--replay ([\w-]+)", ci).group(1)


def test_every_replay_command_names_the_recording_ci_replays():
    ci = _ci_recording()
    assert (ROOT / f"evals/recordings/{ci}.jsonl").exists()
    named = re.findall(r"--replay ([a-z0-9][\w-]*)", README)
    assert named, "the README should tell how to replay the recorded run"
    assert set(named) == {ci}, named


def test_pass_hat_k_matches_the_recorded_results():
    ci = _ci_recording()
    free = _result(f"e2e-{ci}-gemini-3.5-flash-lite.json")
    paid = _result(f"e2e-{ci}-flash38-gemini-3.8-flash.json")
    k = free["k"]
    score = lambda run: round(run[f"pass_hat_{k}"] * 10)  # noqa: E731
    claim = f"pass^{k} = **{score(free)}/10** on the default model ({score(paid)}/10 on"
    assert claim in README


def test_run9_and_sealed6_match_their_result_files():
    run5 = _result("e2e-run9-gemini-3.5-flash-lite.json")
    assert f"{run5['passed']}/{run5['total']} = {run5['pass_at_1']:.3f}" in README
    sealed = _result("e2e-sealed6-gemini-3.5-flash-lite.json")
    assert f"pass@1 {sealed['passed']}/{sealed['total']} = {sealed['pass_at_1']:.2f}" in README


def test_held_out_retrieval_matches_its_result_file():
    held = _result("retrieval-heldout-2026-12-14.json")
    claim = f"recall@5 = {held['recall_at_5']:.2f}, MRR = {held['mrr']:.3f} on {held['n']} held-out"
    assert claim in README
    assert (
        f"held-out {held['recall_at_5']:.2f} / {held['mrr']:.3f} on {held['n']} queries" in README
    )


def test_test_count_matches_pytest_collection():
    out = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-p", "no:cacheprovider"],
        capture_output=True,
        text=True,
        cwd=ROOT,
    ).stdout
    n = int(re.search(r"^(\d+) tests? collected", out, re.M).group(1))
    assert f"{n} tests, offline, in CI" in README, n
    assert f"`uv run pytest` runs {n} tests" in README, n
