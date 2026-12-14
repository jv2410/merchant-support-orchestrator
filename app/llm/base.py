"""Provider-agnostic LLM interface used by every agent.

Agents depend only on `LLMClient`, so tests swap in `FakeLLM` and the
runtime swaps providers by configuration.
"""

from dataclasses import dataclass, field
from typing import Any, Protocol

from pydantic import BaseModel


class LLMError(Exception):
    """Raised when no configured provider returns a usable answer."""


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class LLMResponse:
    text: str = ""
    parsed: BaseModel | None = None
    tool_calls: list[ToolCall] = field(default_factory=list)
    input_tokens: int = 0
    output_tokens: int = 0
    model: str = ""
    # Provider's own assistant message, echoed back verbatim in tool loops: some providers
    # attach fields to tool calls that must round-trip (e.g. Gemini thought signatures).
    assistant_message: dict[str, Any] | None = None


class LLMClient(Protocol):
    def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        agent: str,
        schema: type[BaseModel] | None = None,
        tools: list[dict[str, Any]] | None = None,
    ) -> LLMResponse:
        """Return text, a parsed `schema` instance, or tool calls.

        `agent` names the caller (router, knowledge, ...) for logs and for the fake.
        """
        ...
