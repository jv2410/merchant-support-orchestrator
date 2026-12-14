"""Dependencies and helpers shared by the agents."""

from dataclasses import dataclass, field
from datetime import date

from app import clock
from app.config import Settings
from app.llm.base import LLMClient, LLMResponse
from app.state import GraphState, Usage


@dataclass
class Deps:
    llm: LLMClient | None
    retriever: object  # app.rag.retrieve.Retriever (kept loose so tests can pass a fake)
    db_path: str
    settings: Settings = field(default_factory=Settings)
    today: date | None = None

    def day(self) -> date:
        return self.today or clock.today()


TEMPLATES = {
    "blocked": "I can't help with that request. I can answer questions about Getnet products "
    "and about your own sales, deposits and card machines.",
    "out_of_scope": "I'm Getnet's merchant assistant: I can answer questions about Getnet "
    "products and about your own sales, deposits and card machines. I can't help with that "
    "topic.",
    "not_found": "I could not confirm this in Getnet's official sources. If you want, I can "
    "forward your question to a human agent.",
    "unavailable": "I can't process your request right now. Please try again in a few minutes.",
}


def track(state: GraphState, resp: LLMResponse) -> Usage:
    """Adds an LLM response's token usage to the state's running total."""
    usage = state.get("usage") or Usage()
    return Usage(
        input_tokens=usage.input_tokens + resp.input_tokens,
        output_tokens=usage.output_tokens + resp.output_tokens,
        llm_calls=usage.llm_calls + 1,
    )


LANGUAGE = {"en": "Reply in English.", "pt": "Responda em português do Brasil."}


def language_rule(state: GraphState) -> str:
    decision = state.get("decision")
    return LANGUAGE[decision.language if decision else "en"]


def history_messages(state: GraphState, limit: int = 6) -> list[dict]:
    """Previous turns in the roles LLM APIs accept. An operator's reply becomes an
    assistant turn marked "Operator:" (the API has no operator role)."""
    turns = []
    for m in state.get("history", [])[-limit:]:
        if m["role"] == "operator":
            turns.append({"role": "assistant", "content": f"Operator: {m['content']}"})
        elif m["role"] in ("user", "assistant"):
            turns.append({"role": m["role"], "content": m["content"]})
    return turns
