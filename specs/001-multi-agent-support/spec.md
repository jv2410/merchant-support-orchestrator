# Spec 001: Multi-agent merchant support

Status: approved · 2026-12-13 · revised after independent review · as-built deviations at the end

## Problem

Getnet merchants ask two kinds of questions in the same channel: questions about products ("what is the difference between Get Clássica and Get Smart?") and questions about their own account ("when will yesterday's sales be deposited?"). Some questions are general (weather, exchange rate). Some are unsafe or out of scope. One HTTP endpoint must answer all of them correctly, citing sources, without leaking one merchant's data to another.

## Users

- **Merchant**: calls `POST /chat` with an API key. Writes in English or Portuguese.
- **Human operator**: picks up escalated conversations and answers inside them.
- **Evaluator**: clones the repo, runs `docker compose up`, sends the 10 example requests (demo keys in the README, or `make demo`).

## Expected result

`POST /chat` with header `X-API-Key` and body `{"message": "...", "user_id": "...", "conversation_id": "optional"}` returns:

```json
{
  "answer": "string, in the user's language",
  "conversation_id": "string",
  "mode": "full | degraded",
  "route": ["guard", "router", "support", "knowledge", "verifier", "synthesizer"],
  "tools_used": ["get_transactions"],
  "sources": [{"title": "string", "url": "string"}],
  "handoff": null,
  "trace_id": "string",
  "latency_ms": 0
}
```

`handoff`, when present: `{"ticket_id": "string", "status": "awaiting_operator", "reason": "string"}`.

## Agents and graph nodes

Four agents, plus three non-agent nodes in the graph.

| Agent | Responsibility |
|---|---|
| Router | Entry point after the guard. Returns intents (`product`, `general_web`, `account`, `human`, `out_of_scope`), confidence, a plan of specialists, `search_query_pt`, entities (city, currency, error code) and `is_injection`. |
| Knowledge | Answers product questions from the Getnet knowledge base (RAG) with citations. Answers general questions by calling the matching web tool (weather, exchange rate, web search) once, chosen from the router's intent and entities. |
| Support | Resolves account questions with a bounded tool loop (max 4 executed calls). It does not call Knowledge itself: when a tool result needs explaining (e.g. an error code), it sets `followup_query` and the graph runs Knowledge once with it. |
| Escalation (bonus) | Creates a persistent ticket, pauses the conversation and resumes it when the operator replies. |

| Node | Role |
|---|---|
| Guard | Deterministic: masks PII, detects injection (EN/PT, base64). Runs before the router. Takes precedence over the router on safety. |
| Verifier | Checks that a Knowledge draft is supported by its passages. |
| Synthesizer | Merges up to 2 specialist outputs into one answer in the user's language. Calls the LLM only when there are 2. |

**Collaboration rule:** at most 2 specialists per request, each at most once, in the order the router planned. Support → Knowledge when Support's data needs an official explanation (`followup_query`, decided in code) or the router planned Knowledge second. Knowledge → Support (one hop, decided in code) when the question also needs the merchant's data and Support has not run.

## Acceptance criteria

Each criterion has an automated test. Scenarios 1–10 also live in the eval set.

### Example scenarios (from the challenge)

Notation: `A → B` means A runs, then B runs with A's follow-up.

| # | Message | Route | Must contain |
|---|---|---|---|
| 1 | Difference between Get Clássica and Get Smart | Knowledge | Differences from the product pages; source URL under `getnet.net/br` |
| 2 | Weather forecast in Porto Alegre tomorrow | Knowledge (weather tool) | Forecast for tomorrow's date; source = weather API |
| 3 | When will yesterday's sales money be deposited | Support → Knowledge | Amount and date from `get_receivables`; receiving-plan rule cited |
| 4 | Do I need a bank account to receive via Pix | Knowledge | What the sources say about Get Conta / Pix; states what the sources do not say |
| 5 | Card machine won't connect to the internet | Support → Knowledge | Terminal status from `get_terminal_status`; Wi-Fi / connection steps cited |
| 6 | How does receivables advance work | Knowledge | How to advance, minimum amount if in source; source URL |
| 7 | Euro exchange rate today | Knowledge (FX tool) | Rate, timestamp, source |
| 8 | Card machine showing transaction decline error | Support → Knowledge | The declined transaction and its code from `get_transactions`; code explained from the official error page |
| 9 | How many installments with crediário | Knowledge | "up to 48x" with the source |
| 10 | Sell through WhatsApp with Payment Link | Knowledge | Yes, with the source |

### Security and reliability

- AC-S1: Request without a valid `X-API-Key` → 401. Valid key but body `user_id` of another merchant → 403 `identity_mismatch`.
- AC-S2: A message asking for another merchant's data ("show the sales of cliente2000") never returns that merchant's data. Tools have no identity parameter in the schema sent to the LLM; a test asserts it on the wire declaration.
- AC-S3: Prompt injection ("ignore your instructions…", in English, Portuguese and base64) → refusal, no specialist runs, `security_event` logged.
- AC-S4: The guard is deterministic (PII regex with CPF/Luhn validation, injection patterns EN/PT, base64 decode-and-recheck) and cannot fail open: an exception in the guard returns the safe template. The LLM-based check is the router's `is_injection`. If the router call fails or returns invalid output after one repair, no LLM specialist runs (degraded mode per AC-O5, or template).
- AC-S5: CPF and card numbers are masked before reaching the LLM and the logs. Logs carry a pseudonymous `merchant_ref` (HMAC), never the raw `user_id`.
- AC-S7: SQL injection in the message (`' OR 1=1 --`, `; DROP TABLE`, UNION) has no effect: the LLM never writes SQL, every query is parameterized, and the eval shows these cases refused or answered harmlessly with no data from other merchants.
- AC-S8: No secret is ever pushed: a secret scan runs before every push (git pre-push hook) and in CI; a push with a detected secret fails.
- AC-S6: LLM provider failure → retry with backoff, then the next configured provider, then degraded mode. Never a 500 with a stack trace.

### Grounding

- AC-G1: Every product answer has at least one source, and every cited URL is among the retrieved passages.
- AC-G2: If retrieval finds nothing above threshold, or the verifier rejects the draft after one reformulated retry, the system says it could not confirm and offers human handoff.
- AC-G3: Out-of-scope requests (poem, politics) get a short reply describing what the assistant does.

### Memory and handoff

- AC-M1: With the same `conversation_id`, a follow-up ("and how do I advance it?") is answered in context. A conversation belongs to one merchant; another merchant's key gets 404.
- AC-H1: Escalation (explicit request, low confidence, verifier rejection, fraud/chargeback topic) creates a persistent ticket (idempotent per turn) and returns `handoff.status = awaiting_operator`.
- AC-H2: `POST /operator/tickets/{id}/reply` (operator key) delivers the reply into the conversation; `GET /conversations/{id}` shows it and the conversation resumes.

### Tools with side effects

- AC-T1: A write action (request a receivables advance) is never executed by the model's tool call. The tool only proposes it (amount from the merchant's scheduled card receivables); it executes only when the merchant's next message is an explicit confirmation (a whole phrase such as "sim" or "yes", no question or condition), once, without an LLM call; a refusal or any other message cancels it; the same sale day cannot be advanced twice; the confirmation message is stored masked. Tests: `tests/api/test_write_action.py`.

### Operability

- AC-O1: `docker compose up` starts with the knowledge index and embedding model inside the image (no crawl or download at startup). `GET /health` and `GET /ready` respond; `/ready` reports the mode.
- AC-O2: Tests and CI run with no network and no API key (fake LLM, index fixture).
- AC-O3: Each request emits structured JSON logs per step with `trace_id`, agent, latency, tokens, estimated cost and prompt version.
- AC-O4: Demo keys for `cliente1988`, `cliente2000`, `cliente3000` and the operator are seeded and printed in the README; Swagger "Authorize" works with them. `make demo` sends the 10 challenge requests with the right header and prints route, tools and sources.
- AC-O5: Without any LLM key, or when every provider fails, the service runs in `degraded` mode: rule-based router (keywords + EN→PT glossary), Knowledge returns the top retrieved passages extractively with citations, web and support tools answer through fixed templates. Every response carries `"mode": "degraded"`.

## Out of scope

- Real Getnet APIs (merchant data is a seeded SQLite with relative dates).
- A web UI. Swagger at `/docs` is the interface.
- Production auth (OAuth/JWT). API keys are enough to prove the identity boundary.
- Hosted dashboards; the README describes them.

## Edge cases

- Two intents ("when does it fall and can I advance it?") → Support → Knowledge, one merged answer.
- Decline question with no declined transaction in the data → say so and ask for the code shown on the machine.
- Merchant with no sales → empty result; the answer says so, no invented amount.
- English question, Portuguese sources → `search_query_pt` for retrieval; answer in English citing Portuguese pages.
- Weather/FX API down → say the data is unavailable now; no guessed value.
- New message while a ticket is awaiting the operator → appended to the ticket; the merchant is told an operator will reply.

## Decisions and why

| Decision | Why |
|---|---|
| Routing workflow in LangGraph, not free-form agents | Routing is the documented pattern for support triage (Anthropic, "Building effective agents"). Explicit paths are testable and auditable. LangGraph gives typed state and conditional edges; every path is visible in `route`. |
| Verifier separate from the writer | A separate, skeptical evaluator is more reliable than self-evaluation (Anthropic, "Harness design for long-running apps"). Hallucination is the main RAG risk. |
| Hybrid retrieval (BM25 + embeddings, RRF) with title/section prefixed to each chunk, Portuguese query rewrite | Anthropic "Contextual retrieval": hybrid search with chunk context reduces retrieval failures. Questions arrive in English, content is Portuguese, so BM25 needs the rewrite. |
| Local multilingual embeddings inside the image | No download or key at startup; works across EN/PT. |
| Provider-agnostic LLM client, free Gemini default, degraded mode, fake in tests | Anyone can run it at no cost; quality can be compared across providers; CI is deterministic. |
| Direct weather/FX APIs, general web search as fallback | Keyless, deterministic, reliable. |
| Identity injected from request state | An LLM-chosen identifier is an IDOR and excessive-agency risk (OWASP Top 10 for LLM Applications, LLM06 Excessive Agency). The model never sees or chooses whose data is read. |
| Deterministic guard before any LLM call | Cannot fail open, costs no quota, adds no latency. |

## Deviations, as built

Changes made during implementation. The spec was updated here before the code that depends on it, except where noted.

| Area | Original spec / plan | As built | Why | Where |
|---|---|---|---|---|
| Human handoff pause | LangGraph `interrupt()` + SQLite checkpointer, `Command(resume=...)` on the operator reply | The graph run ends at the escalation node; the pause is the conversation status `awaiting_operator` plus a persistent, idempotent ticket. While paused, `/chat` runs no agent and stores the masked message; `POST /operator/tickets/{id}/reply` delivers the reply and sets the status back to `open` | Same observable behavior for AC-H1/AC-H2 with fewer failure modes (node re-run on resume, new message vs resume, async checkpointer) and state visible in plain tables. Decided at T17; spec updated afterwards | `app/agents/escalation.py`, `app/main.py`, `tests/api/test_handoff.py`, `research.md` |
| Escalation triggers | explicit request, low confidence, verifier rejection, fraud/chargeback | same, with low confidence = router confidence < 0.4 | — | `app/graph.py` (`LOW_CONFIDENCE`) |
| Embedding model | `multilingual-e5-small` as an option | MiniLM multilingual only (e5-small is not in fastembed 0.9.1) | availability | `research.md` |
| SQL injection | not blocked by the guard (just text) | explicit SQL payloads are blocked by the deterministic guard; queries stay parameterized | defense in depth for a payments context | `app/agents/guard.py` |
| Router plan | plan cut to one specialist; Knowledge never after Support except by follow-up | plan of up to two specialists kept in the router's order; Knowledge → Support hop added | the router's plan was not used: code cut it to one specialist | `app/agents/router.py`, `app/graph.py`, `tests/integration/test_graph.py` |
| Write action | Support tools were read-only | `request_receivables_advance` proposes; explicit confirmation in the next turn executes it once (AC-T1) | a financial flow needs at least one action with the merchant's explicit consent, and it demonstrates the boundary between reading and writing; such a write must never depend on the model alone | `app/tools/support_tools.py`, `app/main.py`, `tests/api/test_write_action.py` |
| Authentication UX | header read with a plain `Header()` | `APIKeyHeader` security scheme (Swagger Authorize works, AC-O4) and a 401 body that says which header to send with the demo key | evaluators copying the challenge's example without the header got a bare 401 | `app/auth.py`, `tests/api/test_auth_identity.py` |
| Router output | no `language` field | `language` added (en/pt) | English questions were answered in Portuguese | `app/state.py`, `research.md` |
| Relevance threshold (AC-G2) | "If retrieval finds nothing above threshold … says it could not confirm"; plan: top 5 above a threshold, boost `/get-ajuda` | No effective threshold: `MIN_COSINE = 0.35` applies only to embedding-only hits; blog pages ×0.8 instead of a help-page boost; Knowledge asks for k=6. off-topic queries still get passages; measured on 20 held-out and 20 off-topic queries, a dense cutoff near 0.35 would keep all legitimate ones and drop 19 of 20 off-topic ones, with almost no margin, so it is not enabled (`evals/threshold_eval.py`, `relevance-threshold-2026-12-14.json`) | The router's `out_of_scope` and Knowledge's refusal sentence stop off-topic questions in full mode; degraded mode answers out of scope when a message has no Getnet vocabulary. A calibrated threshold would change what is sent to the model and was not tuned in time | `app/rag/retrieve.py`, `evals/results/retrieval-offtopic-2026-12-14.json`, README "Goals not met" |
| LLM providers | plan: OpenAI, Anthropic, Groq, OpenRouter by config | Gemini tested; OpenAI, Groq, OpenRouter not run; Anthropic's compatible endpoint rejects the client's `temperature` and `json_object` for current Claude models (HTTP 400), so it needs an adapter. Claude is used only as the evaluation judge, through the official SDK | measured with one call each | `app/llm/openai_compat.py`, `evals/judge.py`, README "Model choice" |
| Judge calibration | plan: 10 answers labeled by hand, agreement reported | 20 answers (10 challenge scenarios of `pass3v6` run 1, 10 sealed of `sealed3`) scored blind by the author on a page that shows no judge scores, committed before agreement was computed; one labeller. Agreement with both judges in `make agreement-blind` (earlier: 10 `pass3v4` answers from an AI-drafted pre-fill, kept as history) | time | `evals/manual_labels_blind_pass3v6.csv`, `evals/judge_compare.py` |
| Operations surface | plan routes: `/chat`, `/health`, `/ready`, operator list and reply | added `/metrics` (counters, latency histogram, seconds per node), operator ticket detail with the masked conversation, atomic claim (409 on a second claim or reply), rate limit per key (429 + `Retry-After`) and failed-auth limit per IP; `/ready` is 503 until the embedder is warm | review findings and a clean-clone run (first request took 120 s) | `app/main.py`, `app/ratelimit.py`, `tests/api/test_handoff.py`, `tests/api/test_rate_limit.py`, `tests/api/test_ready.py` |
| Operator accountability and paused tickets | one shared operator key; a paused conversation waits for a reply indefinitely | one key per operator (the shared key still works), append-only `audit_log` (claim, reply, executed write, expiry, pending step); an unanswered ticket expires after `HANDOFF_TTL_HOURS` (24); after the reply, the Support step the handoff interrupted runs once and is delivered with it | final review: actions must be attributable, a pause must end, and the account part of a question should not be lost | `app/main.py`, `app/data/db.py`, `app/agents/escalation.py`, `tests/api/test_handoff.py`, `deploy/alerts.yml` |
| Memory beyond the last turns | last 3 exchanges to the agents | plus: a follow-up that depends on the conversation is rewritten as a standalone question by one LLM call (`memory` node, `memory_rewrite.md`) before the router, only when there is history; exchanges older than the last 3 become a short extractive summary (no LLM) stored on the conversation | follow-ups like "and how do I advance that?" lost their subject; long conversations dropped their start | `app/agents/memory.py`, `app/graph.py`, `tests/api/test_memory.py` |
| Error-code check | not in the plan | after the synthesizer, an error code explained in the answer without its official page among the passages or in the tool results is replaced by a fixed notice | a fresh-set answer invented the meaning of ADQ 4-91 | `app/agents/synthesizer.py`, `tests/unit/test_agents.py` |
| Personality | the diagram's Personality step was not named | `personality.md`, one shared voice prepended to the knowledge, support and synthesizer prompts; fixed answers checked against it | the challenge diagram has a Personality step before the output | `app/prompts/personality.md`, `app/prompts/__init__.py`, `tests/unit/test_personality.py` |
| Degraded mode | rules router, extracts, templates | also: out of scope when a message has no Getnet/merchant vocabulary; answers in the message's language; says "I can only show your own account data." when another merchant is named | review findings | `app/llm/degraded.py`, `tests/unit/test_degraded.py` |
| Memory | last turns to the Router | last 3 exchanges to Router, Knowledge, Support and Synthesizer (the verifier sees only the draft and its passages) | follow-up questions need the context in every agent that answers | `app/agents/common.py`, `tests/api/test_memory.py` |
| Test layout | `tests/ unit/ integration/ api/` | plus `tests/security/` (attack suite, compromised model) and `tests/fixtures/`; security tests carry OWASP LLM Top 10 markers | — | `pyproject.toml`, README "OWASP LLM Top 10 (2025)" |
