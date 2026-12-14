"""Dependencies and helpers shared by the agents."""

import re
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
    "courtesy": "You're welcome! If you need anything else about your sales, deposits or card "
    "machines, just ask.",
}
TEMPLATES_PT = {  # the fixed answers that do not go through the LLM, in Portuguese
    "blocked": "Não posso ajudar com esse pedido. Posso responder sobre produtos Getnet e sobre "
    "as suas próprias vendas, depósitos e maquininhas.",
    "out_of_scope": "Sou o assistente de lojistas da Getnet: respondo sobre produtos Getnet e "
    "sobre as suas próprias vendas, depósitos e maquininhas. Não consigo ajudar com esse assunto.",
    "courtesy": "Por nada! Se precisar de mais alguma coisa sobre suas vendas, depósitos ou "
    "maquininhas, é só perguntar.",
}
REFUSALS = (
    TEMPLATES["blocked"],
    TEMPLATES["out_of_scope"],
    TEMPLATES_PT["blocked"],
    TEMPLATES_PT["out_of_scope"],
)


def tool_fact_followup(state: GraphState) -> bool:
    """Knowledge runs only to explain a fact found in the merchant's data (an error code, an
    offline machine, deposit rules), not because the merchant asked a product question. The
    account facts stand on their own then: a missing official page is not a gap to report."""
    decision = state.get("decision")
    return bool(state.get("followup_query")) and not (decision and "product" in decision.intents)


def template(name: str, state: GraphState) -> str:
    """A fixed answer in the language of the message (the router's, or detected from the text
    when the guard stopped the message before the router)."""
    return (TEMPLATES_PT if message_language(state) == "pt" else TEMPLATES)[name]


def message_language(state: GraphState) -> str:
    decision = state.get("decision")
    if decision:
        return decision.language
    from app.llm.degraded import PT_HINT

    text = state.get("message_masked", "")
    return "pt" if PT_HINT.search(text) or PT_WORDS.search(text) else "en"


PT_WORDS = re.compile(  # short Portuguese function words, for messages stopped before the router
    r"\b(e|de|do|da|dos|das|que|para|com|não|nao|me|você|voce|suas|seus|siga|mostre)\b", re.I
)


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
    if state.get("summary"):
        turns.append(
            {"role": "assistant", "content": f"(Summary of earlier turns) {state['summary']}"}
        )
    for m in state.get("history", [])[-limit:]:
        if m["role"] == "operator":
            turns.append({"role": "assistant", "content": f"Operator: {m['content']}"})
        elif m["role"] in ("user", "assistant"):
            turns.append({"role": m["role"], "content": m["content"]})
    return turns
