"""Record / replay: a recorded run is reproduced offline; anything unrecorded fails."""

import pytest

from app.llm.base import LLMError, LLMResponse, ToolCall
from app.llm.fake import FakeLLM
from app.llm.recording import Cassette, RecordingLLM, ReplayLLM, wrap_web_tools
from app.state import RouterDecision

MSGS = [{"role": "user", "content": "When will my money fall?"}]


def test_replay_returns_the_recorded_responses_in_order(tmp_path):
    tape = tmp_path / "t.jsonl"
    decision = RouterDecision(intents=["account"], confidence=0.9, plan=["support"])
    inner = FakeLLM(
        {
            "router": [decision],
            "support": [
                LLMResponse(
                    tool_calls=[ToolCall("c1", "get_receivables", {})],
                    assistant_message={"role": "assistant", "x": 1},
                ),
                "done",
            ],
        }
    )
    rec = RecordingLLM(inner, Cassette(tape))
    rec.complete(MSGS, agent="router", schema=RouterDecision)
    rec.complete(MSGS, agent="support", tools=[{"function": {"name": "get_receivables"}}])
    rec.complete(MSGS + [{"role": "tool", "content": "{}"}], agent="support")

    replay = ReplayLLM(Cassette(tape))
    assert replay.complete(MSGS, agent="router", schema=RouterDecision).parsed == decision
    first = replay.complete(
        MSGS, agent="support", tools=[{"function": {"name": "get_receivables"}}]
    )
    assert first.tool_calls[0].name == "get_receivables"
    assert first.assistant_message == {"role": "assistant", "x": 1}
    assert (
        replay.complete(MSGS + [{"role": "tool", "content": "{}"}], agent="support").text == "done"
    )


def test_unrecorded_call_is_a_miss_not_a_provider_call(tmp_path):
    replay = ReplayLLM(Cassette(tmp_path / "empty.jsonl"))
    with pytest.raises(LLMError):
        replay.complete(MSGS, agent="router")
    assert replay.cassette.misses == 1


def test_web_tools_are_recorded_and_replayed(tmp_path):
    import types

    calls = []
    module = types.SimpleNamespace(
        get_weather=lambda city, day: calls.append(city) or {"city": city, "summary": "rain"},
        get_exchange_rate=lambda c: {"rate": 6.19},
        web_search=lambda q, **kw: {"results": []},
    )
    tape = tmp_path / "w.jsonl"
    wrap_web_tools(module, Cassette(tape), "record")
    assert module.get_weather("Porto Alegre", "tomorrow")["summary"] == "rain"

    offline = types.SimpleNamespace(get_weather=None, get_exchange_rate=None, web_search=None)
    wrap_web_tools(offline, Cassette(tape), "replay")
    assert offline.get_weather("Porto Alegre", "tomorrow") == {
        "city": "Porto Alegre",
        "summary": "rain",
    }
    assert calls == ["Porto Alegre"]  # the live tool ran once, at recording time


def test_ci_recording_matches_the_current_prompts_and_tools():
    """Fails when a prompt or a tool schema changed after the recording CI replays.
    Fix: record again (`make record`) and commit the new cassette."""
    import json
    import re
    from pathlib import Path

    from app.llm.recording import code_fingerprint

    root = Path(__file__).resolve().parents[2]
    target = re.search(r"--replay (\S+)", (root / ".github/workflows/ci.yml").read_text()).group(1)
    meta = json.loads((root / f"evals/recordings/{target}.meta.json").read_text())
    assert meta["fingerprint"] == code_fingerprint(), (
        f"recording '{target}' was made with other prompts/tools: run `make record`"
    )
    from evals.run_eval import dataset_sha

    assert meta["dataset_sha"] == dataset_sha(root / meta["dataset"]), (
        f"recording '{target}' was made with another dataset: run `make record`"
    )


def test_replay_uses_the_dataset_the_recording_was_made_with():
    from evals.run_eval import ROOT, dataset_for

    assert dataset_for("sealed6", "") == ROOT / "evals/sealed_test.jsonl"
    assert dataset_for("pass3v8", "") == ROOT / "evals/dataset.jsonl"
    assert dataset_for("sealed6", "evals/fresh_set.jsonl") == ROOT / "evals/fresh_set.jsonl"
    assert dataset_for("", "") == ROOT / "evals/dataset.jsonl"
