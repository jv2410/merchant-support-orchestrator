"""Customer Support agent: bounded tool loop over the authenticated merchant's data."""

import json
import re

from app.agents.common import Deps, history_messages, language_rule, track
from app.llm import degraded
from app.prompts import load_prompt
from app.state import GraphState
from app.tools.support_tools import SUPPORT_TOOLS, run_tool

MAX_TOOL_CALLS = 4


def resolve(state: GraphState, deps: Deps) -> dict:
    if deps.llm is None:
        return _resolve_degraded(state, deps)
    _, prompt = load_prompt("support")
    messages = [
        {
            "role": "system",
            "content": prompt.replace("{today}", deps.day().isoformat())
            + f"\n\n{language_rule(state)}",
        },
        *history_messages(state),
        {"role": "user", "content": state["message_masked"]},
    ]
    tool_results, tools_used = (
        list(state.get("tool_results", [])),
        list(state.get("tools_used", [])),
    )
    calls, usage_state, reminded = 0, dict(state), False
    while True:
        resp = deps.llm.complete(messages, agent="support", tools=SUPPORT_TOOLS)
        usage_state["usage"] = track(usage_state, resp)
        if not resp.tool_calls and calls == 0 and _asks_about_account(state) and not reminded:
            # An account question answered without reading any data: ask once more.
            reminded = True
            messages += [{"role": "assistant", "content": resp.text}, NEEDS_DATA]
            continue
        if not resp.tool_calls:
            break
        if calls >= MAX_TOOL_CALLS:
            # The model still wants tools after the cap: one last call without tools, so the
            # answer is written from the data already read (never an empty reply).
            messages.append(TOOL_LIMIT_REACHED)
            resp = deps.llm.complete(messages, agent="support")
            usage_state["usage"] = track(usage_state, resp)
            break
        messages.append(resp.assistant_message or _assistant_message(resp))
        for tc in resp.tool_calls:
            if calls >= MAX_TOOL_CALLS:
                # The API needs an answer for every tool call id, so the excess gets an error.
                result = {"error": f"tool call limit ({MAX_TOOL_CALLS}) reached; not executed"}
            else:
                calls += 1
                # Identity comes from the graph state, never from the model's arguments.
                result = run_tool(
                    tc.name,
                    tc.arguments,
                    merchant_id=state["merchant_id"],
                    db_path=deps.db_path,
                    today=deps.today,
                    conversation_id=state.get("conversation_id"),
                )
                tool_results.append({"tool": tc.name, "result": result})
                tools_used.append(tc.name)
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": json.dumps(result, ensure_ascii=False),
                }
            )
    text = resp.text.strip()
    if not text and tool_results:  # still nothing written: the data itself, templated
        text = degraded.account_answer(tool_results, lang=_lang(state))
    if calls == 0 and _asks_about_account(state):
        text = degraded.TEXT[_lang(state)]["no_account_data"]  # never an account answer sans data
    return {
        "drafts": [*state.get("drafts", []), _own_data_note(state) + text],
        "tool_results": tool_results,
        "tools_used": tools_used,
        "followup_query": followup_for(state, tool_results),
        "usage": usage_state["usage"],
        "route": [*state.get("route", []), "support"],
    }


def _resolve_degraded(state: GraphState, deps: Deps) -> dict:
    """No LLM: keyword-chosen tools for the authenticated merchant, templated answer."""
    results = [
        {
            "tool": name,
            "result": run_tool(
                name, args, merchant_id=state["merchant_id"], db_path=deps.db_path, today=deps.today
            ),
        }
        for name, args in degraded.support_tools_for(state["message_masked"])
    ]
    return {
        "drafts": [
            *state.get("drafts", []),
            _own_data_note(state) + degraded.account_answer(results, lang=_lang(state)),
        ],
        "tool_results": [*state.get("tool_results", []), *results],
        "tools_used": [*state.get("tools_used", []), *[r["tool"] for r in results]],
        "followup_query": followup_for(state, results),
        "route": [*state.get("route", []), "support"],
    }


TOOL_LIMIT_REACHED = {
    "role": "user",
    "content": f"(Note from the system, not the merchant.) The limit of {MAX_TOOL_CALLS} tool "
    "calls was reached. Answer now, only from the tool results above; say what is missing.",
}
NEEDS_DATA = {
    "role": "user",
    "content": "(Note from the system, not the merchant.) This is a question about the "
    "merchant's own account: call the tools that read their data before answering, and answer "
    "only from what they return.",
}


def _asks_about_account(state: GraphState) -> bool:
    decision = state.get("decision")
    return bool(decision and "account" in decision.intents)


def _lang(state: GraphState) -> str:
    decision = state.get("decision")
    return decision.language if decision else "en"


def _own_data_note(state: GraphState) -> str:
    """Said up front when the message asks for another merchant's data (never shown anyway)."""
    if degraded.mentions_other_merchant(state["message_masked"], state["merchant_id"]):
        note = degraded.TEXT[_lang(state)]["own_data_only"]
        return note.format(merchant=state["merchant_id"]) + "\n\n"
    return ""


def _assistant_message(resp) -> dict:
    """OpenAI-format assistant turn for providers that do not return their own (and the fake)."""
    return {
        "role": "assistant",
        "content": resp.text or None,
        "tool_calls": [
            {
                "id": tc.id,
                "type": "function",
                "function": {"name": tc.name, "arguments": json.dumps(tc.arguments)},
            }
            for tc in resp.tool_calls
        ],
    }


TERMINAL_ID = re.compile(r"\bT-\d{4}-[A-Z]\b", re.I)
MODEL_WORDS = {
    "smart": "get smart",
    "classica": "get clássica",
    "clássica": "get clássica",
    "classic": "get clássica",
}


def asked_terminals(message: str, terminals: list[dict]) -> set[str]:
    """Terminal ids the question names, by id or by model ("my Get Clássica"); empty when it
    names none, and then every machine counts."""
    text = message.lower()
    ids = {m.upper() for m in TERMINAL_ID.findall(message)}
    models = {model for word, model in MODEL_WORDS.items() if word in text}
    return ids | {t["terminal_id"] for t in terminals if t.get("model", "").lower() in models}


def followup_for(state: GraphState, tool_results: list[dict]) -> str | None:
    """What Knowledge should explain after Support, decided by code from the data.

    Specific facts found in the data come first (an error code, an offline machine), then a
    product question asked in the same message, then the deposit rules.
    """
    decision = state["decision"]
    # Every successful call, in order: the same tool can run more than once (e.g. yesterday,
    # then today), and a later empty result must not hide an earlier finding.
    ok = [r for r in tool_results if "error" not in r["result"]]

    def rows(tool: str, key: str) -> list[dict]:
        return [row for r in ok if r["tool"] == tool for row in r["result"].get(key, [])]

    asked = asked_terminals(
        state.get("message_masked", ""), rows("get_terminal_status", "terminals")
    )
    for txn in rows("get_transactions", "transactions"):
        if txn.get("decline_code") and (not asked or txn.get("terminal_id") in asked):
            return f"Erro {txn['decline_code']} transação recusada"
    for terminal in rows("get_terminal_status", "terminals"):
        if asked and terminal["terminal_id"] not in asked:
            continue  # another machine's error does not explain the one asked about
        if terminal["status"] != "online":
            code = terminal.get("last_error") or ""
            return f"maquininha sem conexão internet wi-fi {code}".strip()
    if "product" in decision.intents and decision.search_query_pt:
        return decision.search_query_pt
    if rows("get_receivables", "receivables"):
        return "prazo de recebimento das vendas plano de recebimento"
    return None
