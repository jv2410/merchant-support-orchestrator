"""Scripted LLM for tests: no network, deterministic answers per agent."""

from collections import defaultdict, deque
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel

from app.llm.base import LLMError, LLMResponse

Script = LLMResponse | BaseModel | str | Exception | Callable[[list[dict[str, Any]]], Any]
VALID_ROLES = {"system", "user", "assistant", "tool"}  # what OpenAI-compatible APIs accept


class FakeLLM:
    """Returns queued responses for each agent, in order.

    A queued item can be an `LLMResponse`, a Pydantic model (returned as
    `parsed`), a string (returned as `text`), an exception (raised), or a
    callable that receives the messages and returns any of those.
    """

    def __init__(self, scripts: dict[str, list[Script]] | None = None):
        self._queues: dict[str, deque[Script]] = defaultdict(deque)
        self.calls: list[dict[str, Any]] = []
        for agent, items in (scripts or {}).items():
            self._queues[agent].extend(items)

    def add(self, agent: str, *items: Script) -> None:
        self._queues[agent].extend(items)

    def complete(self, messages, *, agent, schema=None, tools=None) -> LLMResponse:
        bad = {m.get("role") for m in messages} - VALID_ROLES
        if bad:  # a real provider answers HTTP 400 here
            raise ValueError(f"invalid message role(s) sent by '{agent}': {sorted(bad)}")
        self.calls.append({"agent": agent, "messages": messages, "schema": schema, "tools": tools})
        if not self._queues[agent]:
            raise LLMError(f"FakeLLM has no scripted response left for agent '{agent}'")
        item = self._queues[agent].popleft()
        if callable(item) and not isinstance(item, BaseModel):
            item = item(messages)
        if isinstance(item, Exception):
            raise item
        if isinstance(item, LLMResponse):
            return item
        if isinstance(item, BaseModel):
            return LLMResponse(parsed=item, model="fake")
        return LLMResponse(text=str(item), model="fake")

    def tools_sent(self, agent: str) -> list[dict[str, Any]]:
        """Tool declarations sent to the model by `agent`, as seen on the wire."""
        return [t for c in self.calls if c["agent"] == agent for t in (c["tools"] or [])]
