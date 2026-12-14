"""Evidence the assistant had for each answer, rebuilt offline by replaying a recording.

The judge originally saw only excerpts of the pages an answer cited, so claims taken from
tool results (the merchant's seeded sales, weather, exchange rate) looked unsupported. This
replays run 1 of a recording (no key, no network) and keeps, per case, what the agents were
given: the retrieved passages (Knowledge's input) and the tool results (Knowledge's web tool
result, Support's tool messages).

  uv run python -m evals.judge_evidence pass3v3   # -> evals/results/evidence-pass3v3-run1.json
"""

import json
import os
import sys

from evals import run_eval
from evals.run_eval import ROOT

PASSAGES, TOOLS = "passages", "tools"


def split_call(agent: str, messages: list[dict]) -> dict[str, list[str]]:
    """Passages and tool results found in the messages of one LLM call."""
    found = {PASSAGES: [], TOOLS: []}
    if agent == "knowledge":
        user = messages[-1]["content"]
        for marker, kind in (("\n\nPassages:\n", PASSAGES), ("\n\nTool result (", TOOLS)):
            if marker in user:
                found[kind].append(
                    user.split(marker, 1)[1]
                    if kind == PASSAGES
                    else "Tool result (" + user.split(marker, 1)[1]
                )
    elif agent == "support":
        found[TOOLS] += [m["content"] for m in messages if m["role"] == "tool"]
    return found


class Capture:
    """Wraps the replay LLM and keeps the evidence of the case being run."""

    def __init__(self, inner):
        self.inner, self.current = inner, {PASSAGES: [], TOOLS: []}

    def complete(self, messages, *, agent, schema=None, tools=None):
        for kind, items in split_call(agent, messages).items():
            self.current[kind] += [i for i in items if i not in self.current[kind]]
        return self.inner.complete(messages, agent=agent, schema=schema, tools=tools)


def collect(name: str) -> dict[str, dict[str, list[str]]]:
    from app.llm.recording import Cassette, ReplayLLM, wrap_query_embeddings, wrap_web_tools
    from app.rag import index as rag_index
    from app.tools import web_tools

    folder = ROOT / "evals/recordings"
    meta = json.loads((folder / f"{name}.meta.json").read_text())
    os.environ["FREEZE_DATE"] = meta["freeze_date"]
    cassette = Cassette(folder / f"{name}.jsonl")
    wrap_web_tools(web_tools, cassette, "replay")
    wrap_query_embeddings(rag_index, cassette, "replay")
    llm = Capture(ReplayLLM(cassette))
    evidence: dict[str, dict[str, list[str]]] = {}
    grade = run_eval.grade

    def grade_and_close(case, body):  # called once per case, after its last request
        evidence[case["id"]] = llm.current
        llm.current = {PASSAGES: [], TOOLS: []}
        return grade(case, body)

    run_eval.grade = grade_and_close
    try:
        only = set(meta["only"]) if meta["only"] else None
        result = run_eval.run(only, 0, llm=llm, model=meta["model"])
    finally:
        run_eval.grade = grade
    recorded = (meta.get("runs") or [meta["cases"]])[0]
    if cassette.misses or any(c["answer"] != recorded[c["id"]]["answer"] for c in result["cases"]):
        sys.exit("replay does not reproduce run 1: evidence would not match the judged answers")
    return evidence


def main() -> None:
    name = sys.argv[1]
    out = ROOT / f"evals/results/evidence-{name}-run1.json"
    out.write_text(json.dumps(collect(name), indent=2, ensure_ascii=False))
    print(f"saved {out}")


if __name__ == "__main__":
    main()
