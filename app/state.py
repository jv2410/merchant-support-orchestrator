"""Typed state shared by every node of the graph.

`merchant_id` is set from the authenticated API key before the graph runs.
No node lets the LLM write it, and no tool schema exposes it.
"""

from typing import Literal, TypedDict

from pydantic import BaseModel, Field

Intent = Literal["product", "general_web", "account", "human", "out_of_scope"]
Specialist = Literal["knowledge", "support", "escalation"]


class Entities(BaseModel):
    city: str | None = None
    date: str | None = None
    currency: str | None = None
    error_code: str | None = None


class RouterDecision(BaseModel):
    """Output contract of the router prompt."""

    intents: list[Intent] = Field(min_length=1)
    confidence: float = Field(ge=0, le=1)
    plan: list[Specialist] = Field(min_length=1, max_length=2)
    search_query_pt: str = ""
    entities: Entities = Field(default_factory=Entities)
    is_injection: bool = False
    language: Literal["en", "pt"] = "en"


class Passage(BaseModel):
    n: int
    url: str
    title: str
    text: str
    score: float


class Source(BaseModel):
    title: str
    url: str


class Verdict(BaseModel):
    """Output contract of the verifier prompt."""

    grounded: bool
    unsupported_claims: list[str] = Field(default_factory=list)


class Handoff(BaseModel):
    ticket_id: str
    status: Literal["awaiting_operator", "answered"] = "awaiting_operator"
    reason: str


class Usage(BaseModel):
    input_tokens: int = 0
    output_tokens: int = 0
    llm_calls: int = 0


class GraphState(TypedDict, total=False):
    # Set by the API layer, never by a model.
    merchant_id: str
    conversation_id: str
    trace_id: str
    mode: Literal["full", "degraded"]
    # Input: the raw message is cleared by the guard, which keeps only the masked copy.
    message_raw: str
    message_masked: str
    block_reason: str | None
    history: list[dict]
    blocked: bool
    # Router output.
    decision: RouterDecision
    # Specialist work.
    passages: list[Passage]
    tool_results: list[dict]
    followup_query: str | None
    drafts: list[str]
    sources: list[Source]
    verdict: Verdict | None
    refused: bool
    retries: int
    escalate_reason: str | None
    message_user: str  # the merchant's words when memory rewrote the message
    summary: str  # summary of the exchanges older than the recent turns
    handoff_answered: bool  # a human already answered a ticket in this conversation
    courtesy: bool
    handoff: Handoff | None
    # Result and bookkeeping.
    answer: str
    route: list[str]
    tools_used: list[str]
    usage: Usage
