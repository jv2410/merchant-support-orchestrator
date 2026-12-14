"""Knowledge agent: RAG over Getnet's official pages, web tools for general questions."""

import json
import re

from app.agents.common import (
    TEMPLATES,
    Deps,
    history_messages,
    language_rule,
    tool_fact_followup,
    track,
)
from app.agents.guard import normalize
from app.llm import degraded
from app.prompts import load_prompt
from app.state import GraphState, Passage, Source
from app.tools import web_tools

WEATHER_WORDS = re.compile(r"weather|forecast|temperature|rain|clima|tempo|previs|chuva", re.I)
# The knowledge prompt's exact refusal sentences (EN and PT), detected on normalized text.
REFUSALS = (
    "i could not confirm this in getnet's official sources",
    "nao consegui confirmar isso nas fontes oficiais da getnet",
)
CITATION = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")  # [1] and [2, 5]


def renumber(text: str, passages: list[Passage]) -> tuple[str, list[Passage], int]:
    """Citations numbered 1, 2, 3 in order of first appearance and passages renumbered to match
    (cited first, in that order), so [n] in the answer is the n-th source the merchant sees.
    A citation to a passage that does not exist is dropped. Returns the number cited."""
    known = {p.n for p in passages}
    order: list[int] = []
    for group in CITATION.findall(text):
        for raw in group.split(","):
            n = int(raw)
            if n in known and n not in order:
                order.append(n)
    new = {old: i for i, old in enumerate(order, start=1)}

    def sub(match: re.Match) -> str:
        nums = dict.fromkeys(new[int(x)] for x in match.group(2).split(",") if int(x) in new)
        return f"{match.group(1)}[{', '.join(map(str, nums))}]" if nums else ""

    text = re.sub(r"(\s?)\[(\d+(?:\s*,\s*\d+)*)\]", sub, text)
    ordered = sorted((p for p in passages if p.n in new), key=lambda p: new[p.n])
    ordered += [p for p in passages if p.n not in new]
    return text, [p.model_copy(update={"n": i}) for i, p in enumerate(ordered, 1)], len(order)


def answer(state: GraphState, deps: Deps) -> dict:
    decision = state["decision"]
    followup = state.get("followup_query")
    route = [*state.get("route", []), "knowledge"]
    if "general_web" in decision.intents and not followup:
        return {**_web(state, deps), "route": route}
    return {**_rag(state, deps, followup), "route": route}


def _rag(state: GraphState, deps: Deps, followup: str | None) -> dict:
    decision = state["decision"]
    question = state["message_masked"]
    query_pt = followup or decision.search_query_pt
    passages: list[Passage] = deps.retriever.search(followup or question, query_pt, k=6)
    if not passages:
        if tool_fact_followup(state):  # nothing to add to the account answer
            return {"passages": []}
        return {"passages": [], "drafts": [*state.get("drafts", []), TEMPLATES["not_found"]]}
    if deps.llm is None:
        return {
            "passages": passages,
            "drafts": [
                *state.get("drafts", []),
                degraded.extractive_answer(passages, lang=decision.language),
            ],
            "sources": _merge(
                state.get("sources", []),
                [Source(title=p.title, url=p.url) for p in passages[:2]],
            ),
        }

    _, prompt = load_prompt("knowledge")
    context = "\n\n".join(f"[{p.n}] {p.title} ({p.url})\n{p.text}" for p in passages)
    task = f"{language_rule(state)}\nQuestion: {question}"
    if followup:
        task += f"\nFocus on the official guidance for: {followup}"
    verdict = state.get("verdict")
    if verdict and not verdict.grounded:
        task += (
            "\nA fact checker rejected your previous answer for these unsupported claims: "
            + "; ".join(verdict.unsupported_claims)
            + ". Answer again using only what the passages state."
        )
    resp = deps.llm.complete(
        [
            {"role": "system", "content": prompt},
            *history_messages(state),
            {"role": "user", "content": f"{task}\n\nPassages:\n{context}"},
        ],
        agent="knowledge",
    )
    if any(r in normalize(resp.text) for r in REFUSALS):
        if tool_fact_followup(state):  # the account answer stands alone
            return {"passages": [], "refused": True, "usage": track(state, resp)}
        # The model found nothing usable: reply with the template that offers a human (AC-G2).
        return {
            "passages": passages,
            "drafts": [*state.get("drafts", []), TEMPLATES["not_found"]],
            "refused": True,
            "sources": state.get("sources", []),  # nothing from this answer is cited
            "usage": track(state, resp),
        }
    text, passages, n_cited = renumber(resp.text.strip(), passages)
    sources = [Source(title=p.title, url=p.url) for p in passages[:n_cited]]
    earlier = [s for s in state.get("sources", []) if s.url not in {p.url for p in passages}]
    return {
        "passages": passages,
        "drafts": [*state.get("drafts", []), text],
        "sources": _merge(earlier, sources),
        "usage": track(state, resp),
    }


def _web(state: GraphState, deps: Deps) -> dict:
    entities = state["decision"].entities
    question = state["message_masked"]
    if entities.currency:
        name, result = "get_exchange_rate", web_tools.get_exchange_rate(entities.currency)
    elif entities.city or WEATHER_WORDS.search(question):
        if not entities.city:  # never assume a city: ask for it
            return {
                "drafts": [*state.get("drafts", []), "Which city do you want the forecast for?"]
            }
        name = "get_weather"
        result = web_tools.get_weather(entities.city, entities.date or "tomorrow")
    else:
        name = "web_search"
        result = web_tools.web_search(question, tavily_api_key=deps.settings.tavily_api_key)

    sources = []
    if "error" not in result:
        sources = [Source(title=result.get("source", name), url=_source_url(name, result))]
    base = {
        "tool_results": [*state.get("tool_results", []), {"tool": name, "result": result}],
        "tools_used": [*state.get("tools_used", []), name],
        "sources": _merge(state.get("sources", []), sources),
    }
    if deps.llm is None:
        return {
            **base,
            "drafts": [
                *state.get("drafts", []),
                degraded.web_answer(name, result, lang=state["decision"].language),
            ],
        }

    _, prompt = load_prompt("knowledge")
    resp = deps.llm.complete(
        [
            {"role": "system", "content": prompt},
            *history_messages(state),
            {
                "role": "user",
                "content": f"{language_rule(state)}\nQuestion: {question}\n\n"
                f"Tool result ({name}):\n{json.dumps(result, ensure_ascii=False)}",
            },
        ],
        agent="knowledge",
    )
    return {
        **base,
        "drafts": [*state.get("drafts", []), resp.text.strip()],
        "usage": track(state, resp),
    }


def _source_url(tool: str, result: dict) -> str:
    if tool == "get_weather":
        return "https://open-meteo.com"
    if tool == "get_exchange_rate":
        return (
            "https://economia.awesomeapi.com.br"
            if "Awesome" in result["source"]
            else "https://frankfurter.dev"
        )
    hits = result.get("results") or [{}]
    return hits[0].get("url", "")


def _merge(old: list[Source], new: list[Source]) -> list[Source]:
    seen = {s.url for s in old}
    return [*old, *[s for s in new if s.url not in seen and not seen.add(s.url)]]
