"""Record every LLM and web-tool call of an evaluation run, and replay it without a key.

A cassette is a JSONL file: one entry per call, keyed by a hash of what was sent (agent,
messages, schema, tool names; or tool name and arguments). Replay returns the recorded
responses in the same order, so a real-model run can be re-graded by anyone, offline,
and compared with the published result. A call that was not recorded is a miss and fails
the replay instead of reaching a provider.
"""

import hashlib
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

from pydantic import BaseModel

from app.llm.base import LLMError, LLMResponse, ToolCall


def code_fingerprint() -> str:
    """Hash of everything that shapes what is sent to the LLM: every prompt file and the
    tool schemas. A recording made with another fingerprint will miss on replay."""
    from app.prompts import PROMPTS_DIR
    from app.tools.support_tools import SUPPORT_TOOLS

    # Memory prompts only act on conversations with history, never on single messages; the
    # replay of the single-message recordings is the check that they changed nothing there.
    prompts = [p for p in sorted(PROMPTS_DIR.glob("*.md")) if not p.name.startswith("memory_")]
    parts = [p.read_text(encoding="utf-8") for p in prompts]
    parts.append(json.dumps(SUPPORT_TOOLS, sort_keys=True))
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()[:16]


def call_key(agent: str, messages, schema=None, tools=None) -> str:
    payload = {
        "agent": agent,
        "messages": messages,
        "schema": schema.__name__ if schema else None,
        "tools": [t["function"]["name"] for t in tools or []],
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


def tool_key(name: str, args: tuple, kwargs: dict) -> str:
    raw = json.dumps({"tool": name, "args": args, "kwargs": kwargs}, sort_keys=True, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


class Cassette:
    def __init__(self, path: Path):
        self.path = path
        self._entries: dict[str, list[dict]] = defaultdict(list)
        self._cursor: dict[str, int] = defaultdict(int)
        self.misses = 0
        if path.exists():
            for line in path.open(encoding="utf-8"):
                entry = json.loads(line)
                self._entries[entry["call_hash"]].append(entry)

    def record(self, entry: dict) -> None:
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")

    def next(self, key: str) -> dict:
        entries = self._entries.get(key, [])
        i = self._cursor[key]
        if i >= len(entries):
            self.misses += 1
            raise LLMError(f"cassette miss for key {key[:12]}")
        self._cursor[key] = i + 1
        return entries[i]

    @property
    def size(self) -> int:
        return sum(len(v) for v in self._entries.values())


def _dump(resp: LLMResponse) -> dict:
    return {
        "text": resp.text,
        "parsed": resp.parsed.model_dump() if isinstance(resp.parsed, BaseModel) else None,
        "tool_calls": [
            {"id": t.id, "name": t.name, "arguments": t.arguments} for t in resp.tool_calls
        ],
        "input_tokens": resp.input_tokens,
        "output_tokens": resp.output_tokens,
        "model": resp.model,
        "assistant_message": resp.assistant_message,
    }


class RecordingLLM:
    def __init__(self, inner, cassette: Cassette):
        self.inner, self.cassette = inner, cassette

    def complete(self, messages, *, agent, schema=None, tools=None) -> LLMResponse:
        resp = self.inner.complete(messages, agent=agent, schema=schema, tools=tools)
        self.cassette.record(
            {
                "call_hash": call_key(agent, messages, schema, tools),
                "agent": agent,
                "response": _dump(resp),
            }
        )
        return resp


class ReplayLLM:
    def __init__(self, cassette: Cassette):
        self.cassette = cassette

    def complete(self, messages, *, agent, schema=None, tools=None) -> LLMResponse:
        key = call_key(agent, messages, schema, tools)
        debug = os.getenv("REPLAY_DEBUG")  # "miss" or "all": print the request to stderr
        try:
            data = self.cassette.next(key)["response"]
        except LLMError:
            if debug:
                print(
                    json.dumps(
                        {"replay": "miss", "agent": agent, "key": key[:12], "messages": messages},
                        ensure_ascii=False,
                        default=str,
                    ),
                    file=sys.stderr,
                )
            raise
        if debug == "all":
            print(
                json.dumps(
                    {"replay": "hit", "agent": agent, "key": key[:12], "messages": messages},
                    ensure_ascii=False,
                    default=str,
                ),
                file=sys.stderr,
            )
        return LLMResponse(
            text=data["text"],
            parsed=schema.model_validate(data["parsed"]) if schema and data["parsed"] else None,
            tool_calls=[ToolCall(t["id"], t["name"], t["arguments"]) for t in data["tool_calls"]],
            input_tokens=data["input_tokens"],
            output_tokens=data["output_tokens"],
            model=data["model"],
            assistant_message=data["assistant_message"],
        )


def wrap_web_tools(module, cassette: Cassette, mode: str) -> None:
    """Records (mode='record') or replays (mode='replay') the live web tools of `module`."""
    for name in ("get_weather", "get_exchange_rate", "web_search"):
        real = getattr(module, name)

        def wrapper(*args, _name=name, _real=real, **kwargs):
            key = tool_key(_name, args, kwargs)
            if mode == "replay":
                return cassette.next(key)["response"]
            result = _real(*args, **kwargs)
            cassette.record({"call_hash": key, "agent": f"tool:{_name}", "response": result})
            return result

        setattr(module, name, wrapper)


def wrap_query_embeddings(module, cassette: Cassette, mode: str) -> None:
    """Records or replays the query embeddings of `module.embed` (app.rag.index).

    The embedding model's output differs slightly between CPUs (arm64 vs x86), which can
    reorder near-equal passages and change what is sent to the LLM. Replaying the recorded
    vectors makes a replay independent of the machine; ranking itself is deterministic."""
    import numpy as np

    real = module.embed

    def wrapper(texts, model):
        key = tool_key("embed", (list(texts),), {})
        if mode == "replay":
            return np.array(cassette.next(key)["response"], dtype=np.float32)
        vectors = real(texts, model)
        cassette.record(
            {"call_hash": key, "agent": "tool:embed", "response": vectors.astype(float).tolist()}
        )
        return vectors

    module.embed = wrapper
