"""Synthesizer: one reply from up to two specialist drafts (LLM only when there are two)."""

from app.agents.common import TEMPLATES, Deps, history_messages, language_rule, template, track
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


def aligned(answer: str, state: GraphState) -> dict:
    """[n] in the final answer is the n-th item of `sources`: citations renumbered in order of
    appearance and sources reordered to match (uncited sources, e.g. a weather service, last)."""
    from app.agents.knowledge import renumber
    from app.state import Passage, Source

    sources = state.get("sources", [])
    if not sources:
        return {"answer": answer, "sources": []}
    as_passages = [
        Passage(n=i, url=s.url, title=s.title, text="", score=0) for i, s in enumerate(sources, 1)
    ]
    answer, ordered, _ = renumber(answer, as_passages)
    return {"answer": answer, "sources": [Source(title=p.title, url=p.url) for p in ordered]}
