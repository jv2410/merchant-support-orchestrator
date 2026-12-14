"""Synthesizer: one reply from up to two specialist drafts (LLM only when there are two)."""

import json
import re

from app.agents.common import (
    TEMPLATES,
    Deps,
    history_messages,
    language_rule,
    message_language,
    template,
    track,
)
from app.prompts import load_prompt
from app.state import GraphState


def synthesize(state: GraphState, deps: Deps) -> dict:
    route = [*state.get("route", []), "synthesizer"]
    decision = state.get("decision")
    if state.get("blocked") or (decision and decision.is_injection):
        return {"answer": template("blocked", state), "sources": [], "route": route}
    if state.get("courtesy"):
        return {"answer": template("courtesy", state), "sources": [], "route": route}
    if decision and decision.intents == ["out_of_scope"]:
        return {"answer": template("out_of_scope", state), "sources": [], "route": route}

    drafts = [d for d in state.get("drafts", []) if d]
    if not drafts:
        return {"answer": TEMPLATES["unavailable"], "route": route}
    if len(drafts) == 1:
        return {**aligned(drafts[0], state), "route": route}
    if deps.llm is None:
        return {**aligned("\n\n".join(drafts), state), "route": route}

    _, prompt = load_prompt("synthesizer")
    # Drafts are in the order the specialists ran; Knowledge can run before Support.
    route_ = state.get("route", [])
    knowledge_first = "knowledge" in route_ and route_.index("knowledge") < route_.index("support")
    product, account = (drafts[0], drafts[1]) if knowledge_first else (drafts[1], drafts[0])
    resp = deps.llm.complete(
        [
            {"role": "system", "content": prompt},
            *history_messages(state),
            {
                "role": "user",
                "content": f"{language_rule(state)}\nQuestion: {state['message_masked']}"
                f"\n\nAccount answer:\n{account}\n\nProduct answer:\n{product}",
            },
        ],
        agent="synthesizer",
    )
    return {**aligned(resp.text.strip(), state), "usage": track(state, resp), "route": route}


CODE = re.compile(r"\b(?:ADQ|IDL|EXM)\s?-?\s?\d{1,2}-\d{1,3}\b|\bS-\d{3,4}\b", re.I)
NO_PAGE = {
    "en": "I couldn't find the official page for code {code}; I can show the general steps "
    "or call a human agent.",
    "pt": "Não encontrei a página oficial do código {code}; posso mostrar os passos gerais ou "
    "chamar um atendente.",
}


def _key(code: str) -> str:
    return re.sub(r"[\s-]", "", code.upper())


def unsupported_codes(answer: str, state: GraphState) -> str:
    """An error code explained in the answer must come from its official page (a retrieved
    passage) or from the merchant's own data (a tool result). Otherwise the sentences about
    it are replaced by a fixed notice: the meaning of an error code is never guessed."""
    seen = " ".join(f"{p.title} {p.url}" for p in state.get("passages", []))
    seen += " ".join(json.dumps(r, ensure_ascii=False) for r in state.get("tool_results", []))
    known = {_key(c) for c in CODE.findall(seen)} | {
        _key(m) for m in re.findall(r"adq-\d-\d+|idl-\d-\d+|s-\d{3,4}", seen, re.I)
    }
    missing = list(dict.fromkeys(c for c in CODE.findall(answer) if _key(c) not in known))
    if not missing:
        return answer
    sentences = re.split(r"(?<=[.!?])\s+", answer)
    notice = NO_PAGE[message_language(state)].format(code=missing[0])
    out, placed = [], False
    for sentence in sentences:
        if any(_key(c) in {_key(x) for x in CODE.findall(sentence)} for c in missing):
            if not placed:
                out.append(notice)
                placed = True
            continue
        out.append(sentence)
    return " ".join(out)


def aligned(answer: str, state: GraphState) -> dict:
    """[n] in the final answer is the n-th item of `sources`: citations renumbered in order of
    appearance and sources reordered to match (uncited sources, e.g. a weather service, last)."""
    from app.agents.knowledge import renumber
    from app.state import Passage, Source

    answer = unsupported_codes(answer, state)
    sources = state.get("sources", [])
    if not sources:
        return {"answer": answer, "sources": []}
    as_passages = [
        Passage(n=i, url=s.url, title=s.title, text="", score=0) for i, s in enumerate(sources, 1)
    ]
    answer, ordered, _ = renumber(answer, as_passages)
    return {"answer": answer, "sources": [Source(title=p.title, url=p.url) for p in ordered]}
