"""Conversation memory beyond the last turns.

- Follow-up rewrite: when the conversation has history and the latest message depends on it
  ("and how do I advance that?"), one LLM call rewrites it as a standalone question before the
  router. Without history the step does not run, so single-message conversations make exactly
  the same calls as before.
- Summary: exchanges older than the last MEMORY_TURNS become a short summary, built in code
  from the stored (already masked) messages, kept on the conversation and given to the agents
  before the recent turns.
"""

import re

from app.agents.common import Deps, history_messages, track
from app.prompts import load_prompt
from app.state import GraphState

DEPENDS_ON_HISTORY = re.compile(
    r"\b(isso|isto|disso|nisso|desse|dessa|esse|essa|esses|essas|ele|ela|eles|elas|dele|dela|"
    r"it|that|this|those|them|they|its)\b"
    r"|^\W*(e|and|also|tamb[eé]m|what about|e quanto|e como|e se|e o|e a)\b",
    re.I,
)


def needs_rewrite(state: GraphState) -> bool:
    return bool(state.get("history")) and bool(
        DEPENDS_ON_HISTORY.search(state.get("message_masked", ""))
    )


def rewrite(state: GraphState, deps: Deps) -> dict:
    """The standalone question replaces the message for every agent; the merchant's own
    words are kept in `message_user` (what memory stores)."""
    if deps.llm is None:  # rerun on the rule-based graph: no rewrite
        return {}
    _, prompt = load_prompt("memory_rewrite")
    message = state["message_masked"]
    resp = deps.llm.complete(
        [
            {"role": "system", "content": prompt},
            *history_messages(state),
            {"role": "user", "content": f"Latest message: {message}\nStandalone:"},
        ],
        agent="memory_rewrite",
    )
    standalone = resp.text.strip().removeprefix("Standalone:").strip() or message
    # The rewrite is model output: it goes through the same deterministic guard as the
    # merchant's message, so an instruction it carries is blocked before the router.
    from app.agents.guard import run_guard

    checked = run_guard(standalone)
    if checked.blocked:
        return {
            "message_user": message,
            "blocked": True,
            "block_reason": checked.reason,
            "usage": track(state, resp),
            "route": [*state.get("route", []), "memory"],
        }
    standalone = checked.masked
    return {
        "message_user": message,
        "message_masked": standalone,
        "usage": track(state, resp),
        "route": [*state.get("route", []), "memory"],
    }


def summarize(older: list[dict], limit: int = 600) -> str:
    """Short summary of older exchanges: what the merchant asked and the start of each reply,
    from masked stored messages. No LLM call."""
    parts = []
    for m in older:
        text = " ".join(m["content"].split())
        if m["role"] == "user":
            parts.append(f"Merchant asked: {text[:140]}")
        elif m["role"] in ("assistant", "operator"):
            parts.append(f"{'Operator' if m['role'] == 'operator' else 'Assistant'}: {text[:120]}")
    summary = " | ".join(parts)
    if len(summary) <= limit:
        return summary
    # Keep the start (the subject and the data first mentioned) and the end (the latest
    # older turns), within the same total size.
    head, tail = summary[: limit // 2].rstrip(), summary[-(limit // 2) :].lstrip()
    return f"{head} … {tail}"
