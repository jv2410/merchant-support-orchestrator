"""LLM judge: provider and model are configurable; offline with FakeLLM / a fake SDK."""

import json
from types import SimpleNamespace

from app.llm.base import LLMResponse
from app.llm.fake import FakeLLM
from evals.judge import SCENARIOS, AnthropicJudge, Grade, judge


def _run_file(tmp_path, provider="gemini", model="gemini-3.5-flash-lite"):
    cases = [{"id": sid, "answer": f"answer {sid}", "sources": []} for sid in SCENARIOS]
    run = {"provider": provider, "model": model, "cases": cases}
    path = tmp_path / "e2e-x.json"
    path.write_text(json.dumps({"model": model, "runs": [run]}))
    return path


def _grades():
    return [
        LLMResponse(
            parsed=Grade(correctness=4, groundedness=5, reason="ok"),
            input_tokens=100,
            output_tokens=20,
        )
        for _ in SCENARIOS
    ]


def test_other_family_judge_is_recorded_as_such(tmp_path):
    fake = FakeLLM({"judge": _grades()})
    result = judge(_run_file(tmp_path), client=fake, provider="anthropic")
    assert result["judge_provider"] == "anthropic"
    assert result["judge_model"] == "claude-sonnet-5-5"
    assert result["same_family_as_generator"] is False
    assert result["input_tokens"] == 100 * len(SCENARIOS)
    assert result["output_tokens"] == 20 * len(SCENARIOS)
    assert [c["schema"] for c in fake.calls] == [Grade] * len(SCENARIOS)


def test_same_family_is_decided_by_provider_not_by_model_name(tmp_path):
    fake = FakeLLM({"judge": _grades()})
    result = judge(_run_file(tmp_path), client=fake, provider="gemini", model="any-name")
    assert result["same_family_as_generator"] is True
    assert result["judge_model"] == "any-name"


class _FakeMessages:
    def __init__(self):
        self.kwargs = None

    def parse(self, **kwargs):
        self.kwargs = kwargs
        grade = Grade(correctness=3, groundedness=4, reason="r")
        usage = SimpleNamespace(input_tokens=11, output_tokens=7)
        return SimpleNamespace(parsed_output=grade, usage=usage)


def test_anthropic_judge_builds_a_structured_output_request():
    sdk = SimpleNamespace(messages=_FakeMessages())
    client = AnthropicJudge("k", "claude-sonnet-5-5", sdk=sdk)
    messages = [{"role": "system", "content": "rubric"}, {"role": "user", "content": "q"}]
    resp = client.complete(messages, agent="judge", schema=Grade)
    sent = sdk.messages.kwargs
    assert sent["model"] == "claude-sonnet-5-5"
    assert sent["system"] == "rubric"
    assert sent["messages"] == [{"role": "user", "content": "q"}]
    assert sent["output_format"] is Grade
    assert "temperature" not in sent  # rejected by current Claude models
    assert resp.parsed.correctness == 3
    assert (resp.input_tokens, resp.output_tokens) == (11, 7)
