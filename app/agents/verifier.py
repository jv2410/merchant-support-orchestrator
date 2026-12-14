"""Verifier: an independent check that a Knowledge answer is supported by its passages."""

from app.agents.common import TEMPLATES, Deps, tool_fact_followup, track
from app.prompts import load_prompt
from app.state import GraphState, Verdict

MAX_RETRIES = 1


def verify(state: GraphState, deps: Deps) -> dict:
    route = [*state.get("route", []), "verifier"]
    drafts = list(state.get("drafts", []))
    passages = state.get("passages", [])
    _, prompt = load_prompt("verifier")
    context = "\n\n".join(f"[{p.n}] {p.title} ({p.url})\n{p.text}" for p in passages)
    resp = deps.llm.complete(
        [
            {"role": "system", "content": prompt},
            {"role": "user", "content": f"Answer:\n{drafts[-1]}\n\nPassages:\n{context}"},
        ],
        agent="verifier",
        schema=Verdict,
    )
    verdict: Verdict = resp.parsed
    update = {"verdict": verdict, "usage": track(state, resp), "route": route}
    if verdict.grounded:
        return update
    if state.get("retries", 0) < MAX_RETRIES:
        # Drop the rejected draft; Knowledge answers again knowing what was unsupported.
        return {**update, "drafts": drafts[:-1], "retries": state.get("retries", 0) + 1}
    if tool_fact_followup(state):
        # Only the explanation of a fact from the merchant's data failed: drop it, keep the
        # account answer, no "could not confirm" notice and no handoff.
        urls = {p.url for p in passages}
        kept = [s for s in state.get("sources", []) if s.url not in urls]
        dropped = {**update, "drafts": drafts[:-1], "passages": [], "sources": kept}
        return {**dropped, "verdict": None}  # nothing left to verify or retry
    # Still unsupported after a retry: say so and hand off instead of answering.
    return {
        **update,
        "drafts": [*drafts[:-1], TEMPLATES["not_found"]],
        "sources": [],
        "escalate_reason": "unverified_answer",
    }
