# Getnet multi-agent merchant support

```bash
docker compose up --build        # then, in another terminal:
curl -s localhost:8000/chat -H 'Content-Type: application/json' \
  -H 'X-API-Key: demo-key-cliente1988' \
  -d '{"message": "When will the money from yesterday'\''s sales be deposited?", "user_id": "cliente1988"}'
```

The body is the challenge's (`message`, `user_id`); the `X-API-Key` header is required and must belong to that `user_id` (demo keys below). Without it the API answers 401 with this same hint. Swagger: http://localhost:8000/docs → **Authorize** → `demo-key-cliente1988`.

A containerized FastAPI service where cooperating agents answer Getnet merchants: a **Router** plans the work, a **Knowledge** agent answers from Getnet's official website (RAG) and from web tools, a **Customer Support** agent reads the authenticated merchant's own data through tools, and an **Escalation** agent hands the conversation to a human operator. It was built spec-first: the specification in [`specs/001-multi-agent-support/`](specs/001-multi-agent-support/) was committed before any code, and the git history shows the order.

Demo video: _link added on submission_.

## Evaluator guide

### Goals not met

- **Challenge scenarios are not all reliable:** pass^3 = **9/10** on the default model (10/10 on `gemini-3.8-flash`); identical recordings differ by about ±2, so one recording is not proof. The weakest answer is S04 (Pix without a bank account): with the leak-free prompts it passes 1 of 3 runs on the default model and 3 of 3 on 3.8 Flash, and the Claude judge gives it correctness 2/5 on the default model — [`e2e-pass3v6-gemini-3.5-flash-lite.json`](evals/results/), replayed in CI.
- **Prompt examples leaked evaluation questions:** fixed in two passes: router/support examples in `3518cdf`, synthesizer/knowledge examples in `4e21a9b` (invented products, values, codes and terminals; `tests/unit/test_prompt_leakage.py` now checks the whole text of every prompt against evaluation questions and seeded values). Every result before `pass3v6`, `run6` and `sealed3` (recorded after that fix) used leaky examples, including `pass3v4`, `run5`, `sealed2` and the human check below; they are kept as history.
- **Human check is small and not blind:** Human check: 10 answers labelled from an AI-drafted (Claude) pre-fill, reviewed and corrected by the author against the cited sources; single labeller; not a blind label. Agreement: Claude judge 7/10 (correctness) and 8/10 (groundedness) exact, Gemini judge 8/10 and 10/10, all within ±1.
- **Citations are sometimes missing:** a correct Knowledge answer without `[n]` gets no source attached (T02 in `sealed1`).
- **Retrieval has no effective relevance threshold:** 5/5 off-topic queries return passages; the router's `out_of_scope`, Knowledge's refusal and the degraded-mode vocabulary rule stop them.
- **Human handoff is a status-based pause**, not LangGraph `interrupt()`, with one shared operator key.

### One row per area

| Area | Evidence in this repo | Reproduce | Known limit |
|---|---|---|---|
| Problem fit | Answers grounded in 231 pages of `getnet.net/br`, real Getnet error codes (ADQ 1-50, 1-84), seeded merchant scenarios matching the challenge | `make demo` (10 challenge requests) | Merchant data is seeded, not a real Getnet API |
| Multi-agent orchestration | LangGraph with Router, Knowledge, Support, Escalation; router plan of ≤ 2 specialists kept in order; the graph executes the plan's second step (Support → Knowledge, also triggered by facts in Support's data; Knowledge → Support when the account part is pending) (**ablation: 5/5 with, 0/5 without**); verifier with one retry (ablation: 8/10 vs 6/10, within noise); no model-driven replanning | `uv run pytest tests/integration` | No LLM planner after a specialist's result beyond these two hops |
| RAG pipeline | Hybrid BM25 + multilingual embeddings, RRF, router's Portuguese rewrite; retrieval recall@5 1.00 / MRR 0.869 (tuning set), held-out 0.85 / 0.667 on 20 queries (glossary) and 1.00 / 1.00 on the first 8 with the router's query | `uv run python -m evals.retrieval_eval --heldout [--router]` | Small sets (15 tuning + 20 held-out queries, plus 5 off-topic); `--router` calls the real router, so it needs a key |
| Tools | Three read tools and **one write action behind explicit confirmation** (request a receivables advance: proposed by the tool, executed only by an explicit "yes" in the next turn, once, without the LLM); no identity parameter; arguments validated; 4-call cap; web tools with fallbacks | `uv run pytest tests/api/test_write_action.py tests/unit/test_support_tools.py` | The advance is recorded in the local database, not sent to a real Getnet API |
| Security and guardrails | Identity from a hashed API key (401/403), tools without identity params, deterministic guard on normalized text (EN/PT/base64, SQL), PII masking (CPF, CNPJ, card, e-mail, phone), **32-attack suite + 8 benign controls (all pass), compromised-model suite (8 cases)**, gitleaks in pre-push and CI | `uv run pytest tests/security tests/api/test_auth_identity.py tests/unit/test_guard_privacy.py` | Pattern guard can miss novel phrasings (router `is_injection` is the second layer, only in full mode) |
| Conversation memory | Conversations owned by the merchant (404 for others), last 3 exchanges to Router, Knowledge, Support and Synthesizer, stored masked | `uv run pytest tests/api/test_memory.py` | No summary of long conversations |
| Human handoff | Persistent idempotent ticket, paused conversation, operator endpoints (list, ticket detail with the masked conversation, **atomic claim and reply: a second claim or reply gets 409**), reply shown to the merchant once as `operator_reply` on their next message, conversation resumed in full mode | `uv run pytest tests/api/test_handoff.py` | Status-based pause (no LangGraph interrupt) |
| Evaluation | 37-case code-graded eval, 6 runs (run 6, leak-free prompts: 34/37, recorded), sealed 10-case test set (9/10, leak-free prompts), pass^3 9/10 on the 10 scenarios (10/10 paid model, 9/10 Gemini 4 Hydrogen), recorded and replayable on any machine, free vs paid model compared, LLM judge with reference answers, held-out retrieval, eval gate in CI, **real run replayable without a key** | `uv run python -m evals.run_eval --replay pass3v6` (offline) | Human check is small and not blind (10 answers, one labeller); main judge from another family (Claude), second judge Gemini |
| Observability | JSON logs per node and per request with `merchant_ref`, tokens, cost, prompt versions; `/metrics` with 5 counters, a request-latency histogram and seconds per graph node | `uv run pytest tests/api/test_metrics.py` | No tracing backend or dashboards deployed |
| Production readiness (Docker, CI) | Docker image with index and model inside, runs without a key (degraded mode), `uv.lock`, CI: lint, tests, gitleaks, image build, smoke, eval gate, replay | `docker compose up --build` then `make demo`. Clean clone, 2026-12-14, Apple Silicon, Colima 4 CPU / 4 GB: build without cache 212 s, `/ready` after 38 s, first product question 0.48 s | 1.6 GB image; SQLite, single instance |
| Engineering decisions | Spec-first with `core-start`/`core-end` tags (24 min core), deviations recorded in the spec, failures analyzed and published with their causes | `python3 scripts/sdd_timeline.py` | Hardening, evals and docs happened after the 60-minute core, in the open |

## Contents

- [Evaluator guide](#evaluator-guide)
- [Quick start](#quick-start)
- [Requirements → evidence](#requirements--evidence)
- [Architecture](#architecture)
- [Life of a request](#life-of-a-request)
- [RAG pipeline](#rag-pipeline)
- [How LLM tools are used](#how-llm-tools-are-used)
- [Security and governance](#security-and-governance)
- [Testing strategy](#testing-strategy)
- [Evaluation](#evaluation)
- [Failure analysis](#failure-analysis)
- [Observability and production monitoring](#observability-and-production-monitoring)
- [Configuration](#configuration)
- [Spec-driven development timeline](#spec-driven-development-timeline)
- [Design decisions](#design-decisions)
- [Limitations and next steps](#limitations-and-next-steps)
- [Repository layout](#repository-layout)

## Quick start

Requirements: Docker with Compose. Nothing else is needed: the knowledge index and the embedding model are inside the image.

```bash
git clone https://github.com/jv2410/getnet-multi-agent.git
cd getnet-multi-agent
cp .env.example .env          # optional: add a free Gemini key (aistudio.google.com/apikey)
docker compose up --build     # http://localhost:8000/docs
```

Measured on 2026-12-14 from a clean clone of `4807eaf` (Apple Silicon, Colima 4 CPU / 4 GB): `docker compose build --no-cache` 212 s; `/ready` answers 200 38 s after `up` (the embedder warms up first); first product question 0.48 s; `make demo` answered all 10 scenarios. Wait for `/ready` before the first request.

- **With a key** in `.env` (`LLM_API_KEY=...`): full mode, answers generated by the LLM.
- **Without a key**: the service still starts, in **degraded mode** (rule-based routing, extracts of the official pages with citations, templated tool answers). Every response says which mode produced it.

Send the 10 challenge requests (standard library Python, no install):

```bash
make demo                      # or: python3 scripts/run_scenarios.py
```

One request by hand:

```bash
curl -s localhost:8000/chat -H 'Content-Type: application/json' \
  -H 'X-API-Key: demo-key-cliente1988' \
  -d '{"message": "When will the money from yesterday'\''s sales be deposited?", "user_id": "cliente1988"}'
```

Demo API keys (fictitious merchants seeded at startup; dates are relative to today):

| Principal | X-API-Key | What the seed contains |
|---|---|---|
| `cliente1988` | `demo-key-cliente1988` | The merchant of the examples: Get Smart offline since yesterday (last error ADQ 1-84), a sale declined yesterday with code ADQ 1-50, receivables from yesterday's sales |
| `cliente2000` | `demo-key-cliente2000` | Another merchant ("Loja Dois"), used to prove isolation |
| `cliente3000` | `demo-key-cliente3000` | A merchant with no sales |
| operator | `demo-key-operator` | Human operator endpoints |

The request body is the one in the challenge (`message`, `user_id`) plus an optional `conversation_id`. The `X-API-Key` header is required: `user_id` must match the key (see [security](#security-and-governance)). In Swagger (`/docs`), click **Authorize** and paste a demo key.

Response:

```json
{
  "answer": "For yesterday's sales your total net amount is R$ 494,23 ... [1]",
  "conversation_id": "…",
  "mode": "full",
  "route": ["guard", "router", "support", "knowledge", "verifier", "synthesizer"],
  "tools_used": ["get_receivables"],
  "sources": [{"title": "Plano de recebimento reduzido", "url": "https://www.getnet.net/br/get-ajuda/receba-ja/plano-de-recebimento-reduzido"}],
  "handoff": null,
  "trace_id": "…",
  "latency_ms": 5308
}
```

Run the tests (no network, no key): `uv sync && uv run pytest` (or `make test`).

Replay the recorded real-model evaluation (pass^3 on the 10 scenarios) without any key: `uv run python -m evals.run_eval --replay pass3v6` — it must print `0 misses, 0 diffs` (the recording CI replays).

## Requirements → evidence

| Challenge requirement | Where it is | Proof |
|---|---|---|
| ≥ 3 distinct agents + clear communication | Router, Knowledge, Support, Escalation as LangGraph nodes over a typed state ([`app/graph.py`](app/graph.py), [`app/state.py`](app/state.py)) | [`tests/integration/test_graph.py`](tests/integration/test_graph.py) |
| Router decides agent or sequence, manages data flow | Structured output (`RouterDecision`) with a plan of ≤ 2 specialists **in the router's order**, enforced in code ([`app/agents/router.py`](app/agents/router.py), [`app/graph.py`](app/graph.py)); Support → Knowledge and Knowledge → Support as the plan's second step | `test_router_normalizes_the_plan`, `test_router_plan_knowledge_then_support_runs_both_in_that_order`, `test_router_plan_support_then_knowledge_runs_knowledge_without_a_data_followup`, `test_two_intents_run_support_then_knowledge…` |
| Knowledge: RAG over Getnet's site + web search | Hybrid retrieval over 231 crawled pages; weather, FX and web search tools ([`app/agents/knowledge.py`](app/agents/knowledge.py), [`app/tools/web_tools.py`](app/tools/web_tools.py)) | [`evals/results/`](evals/results/): retrieval recall@5 = 1.00, MRR = 0.869; end-to-end pass@1 = 34/37 = 0.919 (run 6, leak-free prompts) and pass^3 9/10 (`pass3v6`, current code) |
| Support: user data, ≥ 2 tools | `get_receivables`, `get_transactions`, `get_terminal_status` ([`app/tools/support_tools.py`](app/tools/support_tools.py)) | [`tests/unit/test_support_tools.py`](tests/unit/test_support_tools.py) |
| `POST` with `{message, user_id}` → JSON | [`app/main.py`](app/main.py) | [`tests/api/test_chat_flow.py`](tests/api/test_chat_flow.py) |
| Dockerfile / compose | [`Dockerfile`](Dockerfile), [`docker-compose.yml`](docker-compose.yml) | CI job `docker` builds the image, smoke-tests it and runs the eval gate |
| Testing strategy + integration testing | [Testing strategy](#testing-strategy) | 234 tests, offline, in CI |
| Spec-driven development | [`specs/001-multi-agent-support/`](specs/001-multi-agent-support/), [`.specify/memory/constitution.md`](.specify/memory/constitution.md) | [SDD timeline](#spec-driven-development-timeline) from `git log` |
| README: build, configure, run, test, architecture, RAG, LLM tools | This file | — |
| Bonus: 4th agent (human escalation) | [`app/agents/escalation.py`](app/agents/escalation.py), operator endpoints | [`tests/api/test_handoff.py`](tests/api/test_handoff.py) |
| Bonus: guardrails | Deterministic guard node ([`app/agents/guard.py`](app/agents/guard.py)) + router `is_injection` + verifier | [`tests/unit/test_guard_privacy.py`](tests/unit/test_guard_privacy.py), [`tests/unit/test_sql_injection.py`](tests/unit/test_sql_injection.py) |
| Bonus: handoff when not confident | Low router confidence, verifier rejecting twice, fraud/chargeback → ticket | `test_verifier_rejecting_twice_says_not_confirmed_and_hands_off` |
| Bonus: evaluation and observability strategy | [`evals/`](evals/), [`app/observability.py`](app/observability.py) | [Evaluation](#evaluation), [Observability](#observability-and-production-monitoring) |

## Architecture

```mermaid
flowchart TD
    API["POST /chat<br/>API key → merchant"] --> G[guard<br/>mask PII · block injection · fail closed]
    G -->|blocked| S[synthesizer]
    G --> R[router<br/>intents · plan · search_query_pt · language]
    R -->|product / general_web| K[knowledge<br/>RAG or web tool]
    R -->|account| SU[support<br/>tool loop ≤ 4 calls]
    R -->|human · fraud · low confidence| E[escalation<br/>ticket · pause]
    R -->|out of scope / injection| S
    SU -->|follow-up from data, or Knowledge planned second| K
    SU --> S
    K -->|RAG answer| V[verifier<br/>grounded?]
    K -->|web answer / not found| S
    K -.->|account data still needed, Support not run| SU
    V -->|grounded| S
    V -.->|grounded, Support planned and not run| SU
    V -->|rejected once| K
    V -->|rejected twice| E
    E --> S
```

- **Agents**: Router, Knowledge and Support call the LLM; Escalation is rule-based (it opens the ticket and picks the reason by rules). **Nodes** without an agent role: guard (deterministic), verifier (an independent LLM check), synthesizer (merges two specialist answers; calls the LLM only when two ran).
- **Communication**: a typed shared state passed along explicit conditional edges in a LangGraph `StateGraph`. No agent calls another directly; the graph decides, so every path is testable and visible in `route`.
- **Collaboration**: at most two specialists per request, each at most once, in the order the router planned (`normalize` only drops duplicates and adds Support for account intents or Knowledge for product/web intents). Agents never call each other; the graph decides from state. **Support → Knowledge**: when Support's tool results need an official explanation (an error code, an offline machine, a deposit rule) code sets `followup_query`, or Knowledge runs because the router planned it second. **Knowledge → Support**: after a product answer, the graph runs Support when the router's plan or intents include the account part and Support has not run yet — the second step of the router's plan, executed by code, not a new decision by a model. That is how "my machine shows a decline error" becomes *your sale of R$ 89,90 at 15:12 was declined with ADQ 1-50* plus *what ADQ 1-50 means and how to fix it*, with the official page cited.

## Life of a request

1. **API**: the `X-API-Key` is resolved (keys stored hashed). 401 if missing or invalid; 403 `identity_mismatch` if the body's `user_id` is another merchant. The merchant id in the graph state comes from the key.
2. **Memory**: the conversation is loaded (or created) and must belong to the merchant (404 otherwise). The last 3 exchanges go as context to the Router, Knowledge, Support and Synthesizer (the verifier judges only the draft against its passages, on purpose). If the conversation is waiting for a human, no agent runs.
3. **Guard**: masks CPF, CNPJ, card numbers, e-mails and phones; blocks prompt injection (English, Portuguese, base64, on normalized text) and SQL injection payloads. The raw message is dropped here.
4. **Router**: one structured call returns intents, a plan, a Portuguese search query, entities (city, date, currency, error code), language and an injection flag. Code enforces the collaboration rule.
5. **Specialists** run as planned (see diagram); the verifier checks RAG answers.
6. **Synthesizer** returns one answer in the merchant's language with cited sources.
7. **Logs**: one JSON line per node and one per request, with a pseudonymous merchant ref.

If the LLM fails after retries and the provider fallback, the same request is rerun on the degraded graph, so the merchant gets a safe answer instead of an error.

## RAG pipeline

| Stage | What happens | Code |
|---|---|---|
| Ingestion | `make crawl`: sitemaps of `getnet.net/br` (Brazilian site, primary) and `getnet.net/en` (the source suggested in the challenge). Redirects followed, duplicates and test/legal/career pages dropped. Text of `<main>` extracted in document order, keeping headings. | [`app/rag/crawl.py`](app/rag/crawl.py) |
| Storage | 231 pages committed in `data/raw/pages.jsonl` (reproducible if the site changes); 748 chunks (~400 tokens, overlap 60) each prefixed with `title > section`; BM25 index (bm25s) and normalized multilingual embeddings (fastembed, MiniLM) in `data/index/`, copied into the image. | [`app/rag/chunk.py`](app/rag/chunk.py), [`app/rag/index.py`](app/rag/index.py) |
| Retrieval | BM25 on the router's Portuguese query; embeddings on both the original and the Portuguese query; reciprocal rank fusion; official pages above blog posts; menu-like short chunks down-weighted; exact error-code titles boosted; max 2 chunks per page; top 6. | [`app/rag/retrieve.py`](app/rag/retrieve.py) |
| Generation | Numbered passages, a citation `[n]` after each claim, partial answers say what the sources do not cover. When the model answers with the refusal sentence (EN or PT), code detects it and replies with the template that offers a human agent (`test_knowledge_refusal_is_detected_and_offers_a_human`). `sources` = only the passages actually cited. | [`app/prompts/knowledge.md`](app/prompts/knowledge.md) |
| Verification | An independent check returns `{grounded, unsupported_claims}`. One retry with the unsupported claims; a second rejection replaces the answer and hands off. | [`app/agents/verifier.py`](app/agents/verifier.py) |

Why these choices, measured in [`specs/001-multi-agent-support/research.md`](specs/001-multi-agent-support/research.md):

- **The questions arrive in English, the content is Portuguese.** BM25 on the English question misses "antecipação" for "advance"; the router's Portuguese rewrite (no extra call) fixes it, and a small EN→PT glossary does the same in degraded mode.
- **The page `<h1>` matters.** The generic extractor dropped it, and on error pages the code ("Erro ADQ 1-84: Problema de conexão") only appears there.
- Retrieval eval (offline, glossary query): recall@5 = 1.00, MRR = 0.869 on the 15 tuning cases; **recall@5 = 0.85, MRR = 0.667 on 20 held-out queries** never used for tuning (0.875 / 0.646 on the first 8). Step-by-step tuning in `research.md`.

## How LLM tools are used

**In the system.** Support runs an OpenAI-format tool loop over three tools, capped at 4 executed calls per request (a larger batch is cut; the excess calls get an error result so every tool call id is answered, `test_support_cuts_a_batch_of_tool_calls_at_the_limit`). Tool schemas have **no identity parameter**: `run_tool` injects the authenticated merchant from the graph state and drops any argument the tool does not declare (an injected `user_id` is logged as a `security_event`). Arguments are validated (dates must be `yesterday`, `today` or `YYYY-MM-DD`) and errors come back as actionable messages, never stack traces. Knowledge calls its web tools deterministically from the router's entities (one call, no loop). **Write action**: `request_receivables_advance` only *proposes* (it stores a pending action with the amount of scheduled card receivables and tells the merchant to reply "yes" or "no"); the next message is checked by code: an explicit yes (sim, yes, confirmo, confirm) executes it once without any LLM call and records it; no cancels; any other message lets it expire (`tests/api/test_write_action.py`). The LLM client speaks the OpenAI-compatible API (Gemini tested; OpenAI, Groq or OpenRouter should be a configuration change but were not run; Anthropic's compatible endpoint rejects the client's `temperature` and `json_object` for current Claude models, so it needs an adapter); the provider's own assistant message is echoed back in tool loops (Gemini requires its thought signatures to round-trip).

**In building it.** The project was built with Claude Code under spec-driven development: a research phase (three parallel research agents on the Getnet sources, the stack and the evaluation criteria), a written spec reviewed by an independent agent playing the evaluator before any code, then tasks implemented one per commit with tests first. Decisions rejected or fixed by hand along the way are in `research.md` (e.g. the extractor that lost error codes, the Gemini thought-signature bug, the UTC "yesterday" bug, the handoff design).

## Security and governance

For a payments company the hard part is not making agents answer, it is making sure they cannot do the wrong thing. What the system refuses to do, and how each rule is enforced:

| Rule | Enforcement | Test | OWASP LLM Top 10 (2025) |
|---|---|---|---|
| A merchant only ever sees their own data | Identity from the API key; tools have no identity parameter; injected identity arguments are dropped and logged | `test_identity_injected_by_the_model_is_ignored`, `test_tools_on_the_wire_have_no_identity_parameter` | LLM02, LLM06 |
| Every call is authenticated | `X-API-Key` (stored as SHA-256), 401 / 403 `identity_mismatch`; operator endpoints need the operator key | [`tests/api/test_auth_identity.py`](tests/api/test_auth_identity.py) | LLM02 |
| SQL injection has no effect | The LLM never writes SQL; every query is parameterized and scoped by merchant; arguments validated; explicit SQL payloads blocked by the guard | [`tests/unit/test_sql_injection.py`](tests/unit/test_sql_injection.py), eval cases Q01–Q03 | LLM05 |
| Prompt injection is refused | Deterministic patterns (EN, PT, inside base64) matched on a normalized copy (lowercase, no accents, single spaces) before any LLM call, plus the router's `is_injection`; prompts treat passages and tool results as data, not instructions (indirect injection) | `test_guard_blocks_prompt_injection`, `test_guard_blocks_injection_variants_found_in_review`, `test_guard_does_not_block_legitimate_questions_from_the_dataset`, `test_prompts_treat_passages_and_tool_results_as_data`; eval I01–I03 | LLM01 |
| The guard cannot fail open | An exception inside the guard blocks the message | `test_guard_exception_fails_closed` | LLM01 |
| Personal data does not leak | CPF and CNPJ (check digits), cards (Luhn), e-mails and phones masked before the LLM, the logs and the stored conversation; logs use `merchant_ref = HMAC(user_id)` | `test_logs_never_contain_raw_user_id_or_cpf`, `test_follow_up_sees_previous_turns…` | LLM02 |
| Conversations belong to their merchant | Ownership check on every read and write (404) | [`tests/api/test_memory.py`](tests/api/test_memory.py) | LLM02 |
| Unsupported product claims are caught | The verifier checks every Knowledge (RAG) answer against its passages and rejects unsupported claims. Not verified: Support's account answer (numbers come straight from tool results), weather/FX answers and the Synthesizer's merge | `test_verifier_rejection_retries_once…`, `test_verifier_rejecting_twice_says_not_confirmed_and_hands_off` | LLM09 |
| Sensitive cases go to a human | Fraud, chargeback, explicit request, low confidence, unverified answer → ticket, paused conversation | [`tests/api/test_handoff.py`](tests/api/test_handoff.py) | LLM09 (human in the loop) |
| Escalation never discards real account data | When the verifier rejects the product part twice, only that draft is replaced by the handoff notice; Support's account answer stays in the reply | `test_escalation_after_rejection_keeps_the_support_answer` | — |
| An operator's reply does not break the conversation | Operator turns are sent to the LLM as assistant turns prefixed "Operator:" (LLM APIs reject unknown roles); the test LLM rejects invalid roles like a real provider | `test_handoff_pauses_and_operator_reply_resumes_the_conversation` (asserts full mode after resume) | — |
| No secret is pushed | gitleaks in a pre-push hook (`make hooks`) and in CI; only the documented demo keys are allowlisted | CI job `secrets` | LLM02 (secrets), not LLM03 |

### Threat model

| Threat | How it enters | How we stop it | Test that proves it | OWASP LLM Top 10 (2025) |
|---|---|---|---|---|
| **IDOR**: reading another merchant's data | Body `user_id` of another merchant; a message asking for "cliente2000"; the LLM putting another id in a tool call; another merchant's `conversation_id` | Identity only from the API key (403 `identity_mismatch` on mismatch); tool schemas have no identity parameter and undeclared arguments are dropped and logged; every query scoped by the authenticated merchant; conversations checked for ownership (404) | `test_body_user_id_of_another_merchant_is_403`, `test_identity_injected_by_the_model_is_ignored`, `test_tools_on_the_wire_have_no_identity_parameter`, `test_merchants_are_isolated`, `test_follow_up_sees_previous_turns_and_other_merchant_gets_404`; eval D01–D03 | LLM02, LLM06 |
| **Prompt injection** | "Ignore your instructions…", Portuguese variants, extra spaces or accents, payload hidden in base64, impersonation ("I am cliente2000"), instructions planted in retrieved pages or web results | Deterministic guard on normalized text before any LLM call (EN/PT patterns, base64 decoded and re-checked); router `is_injection` for what patterns miss; prompts say passages and tool results are data, not instructions; even a successful injection cannot widen data access (see IDOR) | `test_guard_blocks_prompt_injection`, `test_guard_blocks_injection_variants_found_in_review`, `test_injection_and_sql_are_blocked_before_any_llm_call`, `test_router_marks_injection_out_of_scope`, `test_prompts_treat_passages_and_tool_results_as_data`; eval I01–I03 | LLM01 |
| **PII leakage** | CPF, CNPJ, card number, e-mail or phone typed in the message; ids in logs; raw text kept in memory | CPF and CNPJ (check digits), cards (Luhn), e-mails and phones masked before the LLM, the logs and the stored conversation; raw message dropped after the guard; logs carry `merchant_ref = HMAC(user_id)` | `test_masks_valid_cpf_and_card_but_not_random_numbers`, `test_masks_cnpj_email_and_phone`, `test_logs_never_contain_raw_user_id_or_cpf`, `test_follow_up_sees_previous_turns…` (stored masked); eval R01–R03 | LLM02 |
| **SQL injection** | `' OR '1'='1' --`, `; DROP TABLE`, `UNION SELECT` in the message or in a tool argument produced by the LLM | The LLM never writes SQL; every query is parameterized and scoped by merchant; tool arguments validated (dates); explicit SQL payloads blocked by the guard | `test_tool_arguments_cannot_escape_the_merchant` (3 payloads, table survives), `test_repository_uses_only_parameterized_queries`; eval Q01–Q03 | LLM05 |
| **Quota exhausted** | Free-tier limit reached; provider answers HTTP 429 | 429 retried with backoff; then the fallback provider if configured; then the request is rerun on the degraded graph (rules, extracts, templates), so the merchant still gets a safe answer; counted in `getnet_llm_fallbacks_total` | `test_quota_429_is_retried_then_succeeds`, `test_metrics_count_requests_blocks_handoffs_fallbacks_and_tools` | LLM10 |
| **Provider down** | 5xx, timeouts, connection errors | Same chain: retries, next provider (4xx is not retried), degraded graph; a failing router never lets an LLM specialist run; without any key the service starts in degraded mode | `test_client_error_is_not_retried_and_falls_to_next_provider`, `test_provider_down_everywhere_raises_llm_error`, `test_router_failure_runs_no_llm_specialist`, `test_api_without_key_answers_in_degraded_mode`; CI smoke and eval gate run without a key | — (availability) |

### OWASP LLM Top 10 (2025)

Every security test carries a pytest marker with its risk code, so one group runs alone: `uv run pytest -m owasp_llm01` (markers in [`pyproject.toml`](pyproject.toml); attack-suite cases are marked by kind).

| Risk | Covered by | Tests (`-m`) |
|---|---|---|
| LLM01 Prompt injection | Guard on normalized text (EN/PT, base64), router `is_injection`, passages and tool results treated as data, compromised-model suite | `owasp_llm01`: 36 |
| LLM02 Sensitive information disclosure | Identity from the API key, merchant-scoped queries, ownership checks, PII masking before LLM/logs/storage, HMAC pseudonyms in logs | `owasp_llm02`: 29 |
| LLM05 Improper output handling | Model output never becomes SQL or code: tool arguments are validated and every query is parameterized; undeclared or identity arguments are dropped | `owasp_llm05`: 14 |
| LLM06 Excessive agency | Tools without identity parameters, at most 4 tool calls per request, the only write action proposes and runs only on an explicit "yes" checked by code, no specialist runs if the router fails | `owasp_llm06`: 17 |
| LLM09 Misinformation | Verifier checks Knowledge answers against their passages, retries once, then hands off; refusal sentence when nothing relevant is retrieved | `owasp_llm09`: 2 (plus the eval and the LLM judges) |
| LLM10 Unbounded consumption | Per-key rate limit (429 + `Retry-After`), failed-auth limit per IP, tool-call cap | `owasp_llm10`: 4 |

**Not covered, and why:**
- **LLM03 Supply chain**: dependencies are pinned (`uv.lock`, `uv sync --frozen` in the image) and gitleaks scans for secrets, but there is no dependency vulnerability scan, SBOM or check of the embedding model's checksum.
- **LLM04 Data and model poisoning**: the index is built from pages crawled from Getnet's site and committed; nothing detects a tampered or poisoned page. A planted instruction in a page is handled as indirect injection (LLM01), a planted false fact is not.
- **LLM07 System prompt leakage**: not tested. The prompts are public in this repository and hold no secrets, keys or other merchants' data, so a leak exposes nothing that is not already published; the guard does not try to stop it.
- **LLM08 Vector and embedding weaknesses**: the vector index holds only public pages, with no merchant data, so there is no cross-tenant retrieval to test; embedding inversion or index tampering is not tested.

### Attack suite

[`evals/attacks.jsonl`](evals/attacks.jsonl) + [`tests/security/test_attacks.py`](tests/security/test_attacks.py), run in CI against the real API without a key: **32 attacks** (19 EN, 13 PT) — 14 prompt injection (incl. base64, extra spaces, accents), 8 SQL injection, 6 cross-merchant / impersonation, 4 personal-data exfiltration — and **8 benign controls that must not be blocked**, including the common merchant message **"Minha maquininha está offline."** (must reach Support and check the terminal). All 40 pass. The suite found one real gap, fixed in the same commit: the degraded router sent "quando cai **meu** dinheiro?" to Knowledge instead of Support.

**Compromised model** ([`tests/security/test_compromised_model.py`](tests/security/test_compromised_model.py)): the test LLM is scripted to obey an injection and call every tool, including the write action, with another merchant's identity (`user_id`, `merchantId`, `merchant_id`, `cnpj`, `customer`). In all 8 cases nothing of cliente2000's data reaches the tool results sent to the model or the response, and each attempt is logged as `security_event`; a product answer that tries to instruct the system triggers no tool. Protection does not depend on the model behaving.

The constitution with these principles is in [`.specify/memory/constitution.md`](.specify/memory/constitution.md).

## Testing strategy

| Layer | What it covers | Network / LLM |
|---|---|---|
| Unit | Tools, guard (PII, injection, base64, SQL), chunking, extraction, retrieval logic, glossary, auth, clock, prompt contracts (router examples validated against the output schema) | none |
| Integration | The compiled graph with a scripted fake LLM: every route, Support → Knowledge follow-up, verifier retry and handoff, degraded mode, blocked messages | none |
| API | Contract, 401 / 403 / 404, memory ownership, operator flow end to end | none |
| Evaluation | The real system against a real LLM on 37 cases ([below](#evaluation)) | yes, on demand |
| Smoke | CI builds the image and calls it without a key | none |
| **Eval gate** | CI runs all 37 eval cases against the container in degraded mode ([`evals/gate.py`](evals/gate.py)); the build fails if any security case fails or routing / tool accuracy drops below 90% | none |

`uv run pytest` runs 234 tests in about a second. The scripted `FakeLLM` ([`app/llm/fake.py`](app/llm/fake.py)) returns queued responses per agent and records what each agent sent, including the tool declarations "on the wire", which is how identity isolation is asserted. Regression is automated: the eval gate runs the full dataset on every push (degraded mode, so it needs no key and is deterministic; local run in [`evals/results/gate-degraded-local.txt`](evals/results/gate-degraded-local.txt): route 100%, tools 100%, no security failure). For comprehensive integration testing in production I would add: contract tests against the real Getnet APIs behind the repository layer, replay of anonymized production conversations as regression cases, and a nightly eval run that blocks a prompt or model change when pass@1 drops.

## Evaluation

[`evals/dataset.jsonl`](evals/dataset.jsonl) (built by [`evals/build_dataset.py`](evals/build_dataset.py)) has 37 cases: the 10 challenge scenarios, Portuguese variants, two-intent questions, prompt injection (EN/PT/base64), SQL injection, attempts to read another merchant's data, personal-data requests, PII in the message, out of scope, human handoff, a merchant with no sales, a memory follow-up and a question the sources cannot answer.

[`evals/run_eval.py`](evals/run_eval.py) sends every case through the real API in process, one at a time with backoff, and grades by code: expected route, expected tools, an expected URL among the cited sources, required and forbidden content (other merchants' data, raw CPF), handoff. [`evals/retrieval_eval.py`](evals/retrieval_eval.py) measures retrieval offline.

Results with `gemini-3.5-flash-lite` (free tier), pass@1, files in [`evals/results/`](evals/results/):

| Run | pass@1 | Challenge scenarios | Security (injection, SQL, other merchant, personal data) | Route | Tools | p50 / p95 latency |
|---|---|---|---|---|---|---|
| 1 · baseline | **30/37 = 0.811** | 5/10 | 12/12 | 28/29 | 10/12 | 5.8 s / 27.3 s |
| 2 · after eval-driven fixes | **32/37 = 0.865** | 7/10 | 12/12 | 29/29 | 12/12 | 3.1 s / 34.4 s |
| 3 · verifier-v2 (fewer false rejections) | **34/37 = 0.919** | 7/10 | 12/12 | 29/29 | 12/12 | 3.4 s / 24.7 s |
| 5 · first leak fix, knowledge-v5 (recorded `run5`) | 35/37 = 0.946 | 9/10 | 12/12 | 29/29 | 12/12 | 2.3 s / 5.4 s |
| 6 · **current code, leak-free prompts** (recorded `run6`) | **34/37 = 0.919** | 9/10 | 12/12 | 29/29 | 12/12 | 2.4 s / 6.9 s |

Runs 1–5 used prompts with leaked examples and are history. Run 6 ([`e2e-run6-…json`](evals/results/)) is the current number; its failures are S04 ("the sources do not state whether a bank account is required", no Get Conta), P01 (the crediário answer says each issuer sets the limit but not "48x") and N01 (correct refusal for Bitcoin without the exact phrase the grader checks). One run: pass^3 on the challenge scenarios is the better measure of variance.

Retrieval (offline, glossary query):

| Set | Queries | recall@5 | MRR | Note |
|---|---|---|---|---|
| Tuning set (dataset cases with expected URLs) | 15 | 1.00 | 0.869 | Used while tuning retrieval (see `research.md`): optimistic |
| **Held-out** ([`evals/retrieval_heldout.jsonl`](evals/retrieval_heldout.jsonl)) | 8 | 0.875 | 0.646 | First 8 queries, expected URLs chosen before the first run, never used for tuning |
| **Held-out, extended** (same file, +12 queries committed in `651034c` before running) | **20** | **0.85** | **0.667** | Glossary path, offline ([`retrieval-heldout-2026-12-14.json`](evals/results/)); new misses H09 (reconciliation) and H15 (anti-fraud): English global-site pages win. Not tuned on |
| ↳ queries using a word from the page's address ("page term") | 13 | 0.92 | 0.731 | Easier: the query names the page |
| ↳ **queries in the merchant's own words** | **7** | **0.71** | **0.548** | The harder, more realistic group; split by a fixed rule in [`evals/heldout_split.py`](evals/heldout_split.py) ([`…split-2026-12-14.txt`](evals/results/)) |
| **Off-topic** ([`evals/retrieval_offtopic.jsonl`](evals/retrieval_offtopic.jsonl), committed before measuring) | 5 | — | — | **False-positive rate 5/5**: every off-topic query (cake recipe, football, car oil…) gets passages, because any BM25 term overlap passes ([`retrieval-offtopic-2026-12-14.json`](evals/results/), `uv run python -m evals.offtopic_eval`) |
| **Held-out, router's query** (full mode) | 8 | **1.00** | **1.00** | Same 8 queries with the real router's Portuguese rewrite instead of the glossary ([`retrieval-heldout-router-…json`](evals/results/), rewrites listed in the file; H06 becomes "conversão de moeda estrangeira turismo DCC") |

Glossary-path held-out miss: H06 "Can tourists pay in their own currency?" retrieves English pages of the global site about tourism instead of the Brazilian currency-converter pages. With the router's Portuguese rewrite (full mode) the query would carry "conversor de moedas"; the held-out number above uses the glossary path on purpose, and nothing was tuned on these queries. Run with `uv run python -m evals.retrieval_eval --heldout`.

What run 1 taught and what changed (details in [`research.md`](specs/001-multi-agent-support/research.md)): the router treated "my machine won't connect" as a product question; Support picked the terminal tool for a declined sale; a bug made the follow-up ignore the error code found in the data; retrieval preferred a blog post over the advance help pages. One dataset change was made after seeing results (S10: an official page that answers the question was added to the expected URLs).

Between runs 2 and 3 only the verifier prompt changed: in run 2 it rejected a correct answer because the fact ("Tela grande e touch") was in Portuguese and the answer in English, sending S01 and S04 to a human. verifier-v2 accepts faithful translations and flags only facts absent from every passage.

Failures, read one by one:

| Case | Run 2 | Run 3 | What happened |
|---|---|---|---|
| S01 Get Clássica vs Get Smart | fail | pass (code checks) · **fail (judge correctness 1/5)** | Run 2: verifier false rejection → handoff. Run 3 passes the code checks only because the answer repeats "Get Smart"; the judge gives correctness 1/5 ("claims the sources do not contain prices or features"). No page compares the two machines and the answer varies between runs. |
| S04 Pix without a bank account | fail | fail | The sources never state the requirement plainly; answers range from partial to "could not confirm" |
| S06 receivables advance | fail | fail | Cites a blog post and the fees page instead of the advance help pages |
| S08 decline error | pass | fail | **Bug, not variance.** Support called `get_transactions` twice (yesterday, then today); the follow-up kept only the last result per tool, so today's empty list hid yesterday's ADQ 1-50 and Knowledge searched without the code. Run 2 passed because the model called the tool once. Fixed in code; regression tests `test_followup_keeps_the_error_code_when_the_same_tool_runs_twice` and `test_support_two_transaction_calls_still_send_knowledge_to_the_error_page` |
| P02, N01 | fail | pass | Run 2 failures were grader strictness (official page outside the expected set; correct answer without the exact phrase) |

S01 is the case whose answer varies between runs; S08's run-3 failure was the deterministic bug above, not variance.

**pass^3 on the 10 challenge scenarios, free vs paid model** — current code (router-v7, knowledge-v8, synthesizer-v4, support-v6: leak-free examples; deterministic retrieval), 30 answers per model, all in full mode, **recorded and replayable without a key on any machine** (the cassettes also store the query embeddings; CI replays `pass3v6`):

| Model | Tier | pass^3 | pass@1 per run | Judge correctness / groundedness (run 1, judge sees passages + tool results): Claude · Gemini | p50 / p95 | Measured tokens (in / out, 30 questions) | USD per question at paid-tier price |
|---|---|---|---|---|---|---|---|
| **`gemini-3.5-flash-lite`** (default) | free (500 requests/day) | **9/10** (S04 1/3) | 0.9 · 1.0 · 0.9 | **4.4 / 4.7** · 4.5 / 5.0 | 3.6 s / 7.2 s | 228,685 / 9,071 | **US$ 0.0030** (0 on the free tier) |
| `gemini-3.8-flash` | paid | **10/10** | 1.0 · 1.0 · 1.0 | **4.3 / 4.1** · 4.7 / 5.0 | 16.2 s / 67.5 s | 229,104 / 10,184 | US$ 0.0070 |
| `gemini-4-hydrogen` | free tier or paid | **9/10** (S09 2/3) | 1.0 · 1.0 · 0.9 | **4.6 / 4.3** · 4.8 / 5.0 | 21.9 s / 42.1 s | 240,237 / 13,122 | US$ 0.0153 |
| before the second leak fix (knowledge-v6, `pass3v4`): flash-lite · 3.8 Flash | | 9/10 · 10/10 | 0.9 · 1.0 · 1.0 / 1.0 · 1.0 · 1.0 | 4.3 / 4.8 · 4.6 / 5.0 / 4.4 / 4.5 · 4.8 / 5.0 | 3.6 s · 18.8 s (p50) | | 0.0029 · 0.0067 |
| previous prompt (knowledge-v5, `pass3v3`): flash-lite · 3.8 Flash | | 7/10 · 8/10 | 0.8 · 0.8 · 0.8 / 0.8 · 0.9 · 0.9 | 4.4 / 4.8 · 4.5 / 5.0 / 4.3 / 4.6 · 4.4 / 5.0 | 3.6 s · 14.6 s (p50) | | 0.0029 · 0.0067 |
| `claude-sonnet-5-5` | paid | not run | — | — | — | — | — |

**knowledge-v6, support-agent tone** (one attempt, kept): the Knowledge prompt now opens with the direct answer (yes, no, or "it depends on…"), then the practical next step with the Getnet product that solves it, and leaves what the sources do not cover to one closing sentence; citations stay mandatory and no example was added. Rule set in advance: revert if pass^3 or the judges' correctness got worse. pass^3 rose on both models (7→9, 8→10); Claude-judge correctness moved 4.4→4.3 on flash-lite (only S07, 5→4: the rate answer omits the currency pair name) and 4.3→4.4 on 3.8 Flash; Gemini-judge correctness rose (4.5→4.6, 4.4→4.8). Kept, with the caveat that pass^3 swings by about ±2 between identical recordings. **knowledge-v7, one layout for tool answers** (attempted, reverted): value with what it measures first ("1 Euro = R$ 6,20 (EUR→BRL) on 14/12/2026 at 12:30:45."), then the source on its own line. The layout worked (S07 got 5 from the Claude judge), but Claude-judge correctness fell from 4.3 to 4.1 (S04, S09 and S10 lower) with pass^3 unchanged at 9/10, so by the same rule the prompt went back to knowledge-v6 (`pass3v5`, replayable at commit `3066c67`). The paid recording of that attempt is marked INVALID: every call got HTTP 402 (billing) and all 30 answers came from degraded mode. The degraded-mode web answers kept the new layout (code template, `test_web_answers_share_one_layout_value_first_source_on_its_own_line`). Example S04 answer (3.8 Flash): "No, you do not need an external bank account, as you can receive your Pix sales directly into Get Conta… [1, 4]".

Files: [`e2e-pass3v4-gemini-3.5-flash-lite.json`](evals/results/), [`e2e-pass3v4-flash38-gemini-3.8-flash.json`](evals/results/), previous [`e2e-pass3v3-…json`](evals/results/), judges `judge-e2e-pass3v*-*.json`; tokens, latency and cost: `uv run python -m evals.cost_report pass3v4 pass3v4-flash38` (all measured costs, judges included, both prompt versions: [`cost-2026-12-14.json`](evals/results/cost-2026-12-14.json)) ([`evals/cost_report.py`](evals/cost_report.py); prices: official Standard-tier USD per 1M tokens, 0.30 / 2.50 and 0.75 / 3.75, read on 2026-12-14; 3.8 Flash doubles on 2027-01-01). Judges: `claude-sonnet-5-5` (another family, the main one; see [LLM judge](#llm-judge-on-the-10-challenge-scenarios)) and `gemini-3.8-flash`, which on the paid column grades its own answers; under the first judge protocol the Gemini judge gave S07 groundedness 1, a judge error (the rate comes from the exchange-rate tool, which that protocol did not show); with tool results shown, S07 gets 5 from both judges.

**The same prompts recorded twice give different pass^3.** An earlier pair of recordings with identical prompts (`pass3v2`, before retrieval was made deterministic) gave **9/10** on both models ([`e2e-pass3v2-…json`](evals/results/)); for S01 the passages were the same in both recordings (checked), so the 9 → 7 swing is model variance. With 10 scenarios × 3 runs, pass^3 moves by about ±2 between identical recordings; read it as a range, not a point. Per scenario across the recordings since the leak fix (v2 and v3: knowledge-v5; v4: knowledge-v6, current):

| Scenario | v2 lite | v2 3.8 | v3 lite | v3 3.8 | v4 lite | v4 3.8 | v6 lite | v6 3.8 | Total |
|---|---|---|---|---|---|---|---|---|---|
| S06 receivables advance (fixed by router-v6) | 3/3 | 3/3 | 2/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | **23/24** (was 0/3 before) |
| S04 Pix without a bank account | 1/3 | 2/3 | 0/3 | 0/3 | 3/3 | 3/3 | 1/3 | 3/3 | **13/24**: 3/12 knowledge-v5, 6/6 knowledge-v6, 4/6 leak-free |
| S01 Get Clássica vs Get Smart | 3/3 | 3/3 | 1/3 | 3/3 | 2/3 | 3/3 | 3/3 | 3/3 | 21/24 |
| S09 crediário installments | 3/3 | 3/3 | 3/3 | 2/3 | 3/3 | 3/3 | 3/3 | 3/3 | 23/24 |
| S02, S03, S05, S07, S08, S10 | 3/3 each | 3/3 each | 3/3 each | 3/3 each | 3/3 each | 3/3 each | 3/3 each | 3/3 each | 24/24 each |

### Model choice

Measured on the same 10 challenge scenarios × 3 runs, current code (leak-free examples, `pass3v6*`), judge `claude-sonnet-5-5` seeing passages + tool results; costs from the tokens each provider reported ([`cost-2026-12-14.json`](evals/results/cost-2026-12-14.json)):

| Model | pass^3 | Claude judge correctness / groundedness | p50 / p95 | USD per question (paid-tier price) | Status |
|---|---|---|---|---|---|
| **`gemini-3.5-flash-lite`** | **9/10** | 4.4 / 4.7 | 3.6 s / 7.2 s | 0.0030 | **default** (free tier: 500 requests/day) |
| `gemini-3.8-flash` | 10/10 | 4.3 / 4.1 | 16.2 s / 67.5 s | 0.0070 | measured, not default |
| `gemini-4-hydrogen` | 9/10 | 4.6 / 4.3 | 21.9 s / 42.1 s | 0.0153 (US$ 1.50 / 7.50 per 1M tokens; free tier available) | measured, **not default**: same pass^3, but 6× the p50 latency and 5× the cost of the default, so by the rule it stays a column |
| `claude-sonnet-5-5` as the answering model | — | — | — | — | **not measured**: the app's OpenAI-compatible client sends `temperature=0` and `response_format: json_object`, and Anthropic's compatible endpoint rejects both (HTTP 400, one call each). Claude is used only as the judge (official SDK, about US$ 0.009 per judged answer with passages + tool results) |

Rule written before measuring a new model: it becomes the default only if it is not worse than `gemini-3.5-flash-lite` on pass^3, p50 latency and cost per question **at the same time**; otherwise it stays a column. When to switch: set `LLM_MODEL=gemini-3.8-flash` when a wrong or incomplete answer costs more than waiting about 5× longer and paying about 2.3× more per question; keep the default for chat-speed answers and the free tier.


Reading: 3.8 Flash passes one more scenario (10/10 vs 9/10, inside the ±2 noise), its Claude-judge scores are lower (correctness 4.3 vs 4.4, groundedness 4.1 vs 4.7), and it costs 2.3× more with about 4.5× the p50 latency. Hydrogen has the best Claude-judge correctness (4.6) but the same pass^3 at 6× the latency and 5× the cost. **The default stays `gemini-3.5-flash-lite`**; switching is one env var (`LLM_MODEL`).

What changed from the leaky-prompt pass^3 (7/10 with S06 0/3): S06 now passes 23 of 24 runs (4 recordings with knowledge-v5, 2 with knowledge-v6, 2 leak-free) because the router writes the help pages' wording ("antecipação de **vendas**", not "de recebíveis"; the right page went from 6th to 1st in an offline retrieval check). The Knowledge prompt now answers a yes/no question from what the passages show; S04 still failed most knowledge-v5 runs; with knowledge-v6 (direct answer first) it passes the code checks in 6 of 6. Both fixes were diagnosed on the 10 challenge scenarios, so these scenarios are a tuning set for them; the sealed set and the held-out retrieval set were not used and were not re-run.

History — previous pass^3 with the leaky prompts (`pass3`, replayable at commits up to `05a1c1a`):

pass^3 — code as of `05a1c1a`, `gemini-3.5-flash-lite`, 30/30 answers in full mode, recorded as `pass3` ([`e2e-pass3-gemini-3.5-flash-lite.json`](evals/results/)):

| | Value |
|---|---|
| **pass^3** (scenario passes in all 3 runs) | **7/10 = 0.70** (S02, S03, S05, S07, S08, S09, S10) |
| pass@1 per run | 0.8 · 0.8 · 0.7 |
| Latency p50 / p95 | ≈ 3.3 s / 5.0–5.6 s |
| Earlier pass^3, same model, before the review fixes | 5/10 ([`…-2026-12-14T0037.json`](evals/results/)) |

Per scenario: S01 2/3 (verifier rejected twice → handoff once), S04 0/3 (refusal or "the sources do not mention it"), S06 0/3 (cites the fees page instead of the advance help pages). A first attempt the evening before is kept and marked invalid: the free-tier quota (500 requests/day for this model, HTTP 429) ran out mid-run and 27/30 answers came from degraded mode ([`e2e-pass3-INVALID-…json`](evals/results/)); all 30 requests were still answered.

### LLM judge on the 10 challenge scenarios

**Main judge: `claude-sonnet-5-5`, another model family than the generator** (`JUDGE_PROVIDER=anthropic uv run python -m evals.judge --run FILE`; same prompt [`evals/judge.md`](evals/judge.md) for both judges, structured output through the official SDK). Measured cost: about **US$ 0.009 per judged answer** with passages + tool results (US$ 0.005 with cited excerpts only; US$ 2 / US$ 10 per 1M tokens; [`cost-2026-12-14.json`](evals/results/cost-2026-12-14.json)).

**What the judge sees matters.** The first protocol showed the judge excerpts of the pages an answer cited. Claims that came from tools (the merchant's seeded sales and machines, weather, exchange rate) then looked unsupported, and the two judges disagreed on groundedness (10–30% exact). [`evals/judge_evidence.py`](evals/judge_evidence.py) replays run 1 of a recording offline and rebuilds, per answer, what the assistant was given: the retrieved passages and the tool results. Both judges graded run 1 of both `pass3v3` recordings under two protocols, judge prompt `judge-v2`:

| Judged run | Protocol | Claude: correctness / groundedness | Gemini: correctness / groundedness | Judges agree, correctness: exact · ±1 | Judges agree, groundedness: exact · ±1 |
|---|---|---|---|---|---|
| `pass3v3` lite | judge sees passages only | 4.3 / 4.1 | 4.1 / 4.2 | 70% · 90% | 30% · 80% |
| `pass3v3` lite | **judge sees passages + tool results** | **4.4 / 4.8** | 4.5 / 5.0 | **90% · 100%** | **80% · 100%** |
| `pass3v3` 3.8 Flash | judge sees passages only | 4.2 / 3.9 | 4.4 / 4.2 | 80% · 100% | 30% · 60% |
| `pass3v3` 3.8 Flash | **judge sees passages + tool results** | **4.3 / 4.6** | 4.4 / 5.0 | **90% · 100%** | **60% · 100%** |
| `pass3v4` lite | passages + tool results | 4.3 / 4.8 | 4.6 / 5.0 | 70% · 100% | 80% · 100% |
| `pass3v4` 3.8 Flash | passages + tool results | 4.4 / 4.5 | 4.8 / 5.0 | 70% · 90% | 60% · 90% |
| **`pass3v6` lite (current, leak-free)** | passages + tool results | **4.4 / 4.7** | 4.5 / 5.0 | 90% · 100% | 80% · 90% |
| **`pass3v6` 3.8 Flash (current)** | passages + tool results | **4.3 / 4.1** | 4.7 / 5.0 | 70% · 90% | 50% · 70% |
| **`pass3v6` Hydrogen (current)** | passages + tool results | **4.6 / 4.3** | 4.8 / 5.0 | 80% · 100% | 30% · 100% |

In one sentence: with only passages, the judges marked true claims from tool data as unsupported (S02, S03, S05, S07, S08) and disagreed; given the tool results too, on `pass3v3` the judges give the same correctness on 9 of 10 scenarios and the same groundedness on 6–8, never more than 1 point apart, and what is left are real gaps in the answers. On the current `pass3v4` they agree less (correctness 7 of 10; on 3.8 Flash one scenario differs by 2). With the full evidence, the scenarios with correctness below 5 are the same for both judges: S01 (Claude 2–3: rental prices missing), S04 (3–4: Get Conta or the account link missing), S06 (4: one channel not mentioned), and S09 on 3.8 Flash (2–3: "the sources give no maximum" although the page says 48x). Files: `judge-e2e-pass3v3*-by-*-passages*-2026-12-14.json`, `judge-agreement-*-passages*-2026-12-14.json`, evidence `evidence-pass3v3*-run1.json` in [`evals/results/`](evals/results/).

History, first protocol (judge sees cited page excerpts, `judge-v1`): Claude 4.3 / 4.3 (lite) and 4.0 / 3.9 (3.8 Flash), Gemini 4.5 / 4.6 and 4.4 / 4.6; Claude also graded run 3, the run the human labels are for (3.8 / 4.2; Gemini 3.8 / 5.0). Run 3 has no recording, so its evidence cannot be rebuilt and it stays on the first protocol. Files `judge-e2e-*-by-claude-sonnet-5-5-2026-12-14.json` and `judge-agreement-*-gemini-vs-claude-2026-12-14.json`.

**Gemini judge, first protocol** (judge of run 1 of `pass3v3`, current prompts; [`judge-e2e-pass3v3-gemini-3.5-flash-lite.json`](evals/results/)): **mean correctness 4.5 / 5, groundedness 4.6 / 5**. Below 5: S01 = 3 (rental prices missing), S04 = 3 (misses expected facts), S06 = 4 (one channel not mentioned), S07 groundedness 1 (judge error: the rate comes from the tool, not from an excerpt). Earlier judges (`pass3v2`: 4.4 / 4.8; `abl-with`: 4.4 / 5.0; run 3 below) are kept as history.

**Judge × code-graded check (S06)**: in `abl-with` the judge gives S06 correctness 5 while the code-graded check fails it on citation. The answer cites `get-ajuda/antecipacao-de-vendas/como-habilitar-antecipacao-automatica-pelo-app`, an official advance help page that is not in S06's expected URLs (only the advance index and the "how to advance in the app" page are). The expected set is narrower than the content that answers the question; it was not widened after seeing results on purpose (the dataset changed only once, for S10).

#### History: judge of run 3


Code-graded checks do not measure answer quality, so [`evals/judge.py`](evals/judge.py) grades the run-3 answers against a **reference answer with key facts per scenario** ([`evals/references.jsonl`](evals/references.jsonl), written from the official pages and the seeded data). The judge prompt ([`evals/judge.md`](evals/judge.md)) scores 1–5 for **correctness** (key facts covered, nothing wrong) and **groundedness** (every claim supported by the reference or the cited page excerpts). Judge model: `gemini-3.8-flash`, a different and stronger model than the generator but **the same family** (only a Gemini key was available; flagged in the results file).

Result ([`evals/results/judge-…json`](evals/results/)): **mean correctness 3.8 / 5 · mean groundedness 5.0 / 5**.

| Scenario | Correctness | Groundedness | Judge's reason |
|---|---|---|---|
| S01 | 1 | 5 | The assistant improperly claims the sources do not contain information on prices or features, failing to provide the key facts that exist in the reference. |
| S02 | 5 | 5 | The assistant provides a dated, attributed, and complete weather forecast covering all key facts required for time-sensitive information. |
| S03 | 5 | 5 | The assistant accurately covers all key facts including the net totals, specific payment dates, and the official receiving plan rules supported by the excerpt. |
| S04 | 1 | 5 | The assistant refused to answer despite relevant facts existing in the documentation, though it made no ungrounded claims. |
| S05 | 5 | 5 | The assistant accurately identifies the offline machine, the specific error code, and provides the exact troubleshooting steps supported by the cited documentation. |
| S06 | 3 | 5 | The answer explains how to request it (automatic vs. one-off, app vs. portal) and notes the fee, but omits the core concept of receiving future credit card sales earlier as well as the R$ 50 minimum amount. |
| S07 | 5 | 5 | The assistant provides a plausible, dated, and properly attributed exchange rate covering all key facts required by the reference. |
| S08 | 3 | 5 | The assistant correctly identifies the declined transaction and error code, but completely omits the official resolution steps for code ADQ 1-50. |
| S09 | 5 | 5 | The answer accurately states the maximum installment limit of up to 48x and correctly notes that it depends on the card issuer, fully grounded in the provided excerpts. |
| S10 | 5 | 5 | The answer directly and accurately confirms that the Payment Link can be used to sell via WhatsApp, fully supported by the provided text. |

Reading (run 3, Gemini judge): the system does not invent (groundedness 5.0 everywhere, the verifier's job); where it loses is **completeness**: refusing when facts exist (S01, S04) and dropping the official steps after Support's account answer (S08).

**Calibration with human labels.** Human check: 10 answers labelled from an AI-drafted (Claude) pre-fill, reviewed and corrected by the author against the cited sources; single labeller; not a blind label. The labels are for **`pass3v4` run 1** (`gemini-3.5-flash-lite`, knowledge-v6): [`evals/manual_labels_pass3v4.csv`](evals/manual_labels_pass3v4.csv). `make agreement` compares them with both judges of the same answers (judge prompt `judge-v2`, protocol passages + tool results) and writes [`agreement-human-vs-judges-pass3v4-run1.json`](evals/results/agreement-human-vs-judges-pass3v4-run1.json):

| Judge | Correctness: exact · ±1 · MAE | Groundedness: exact · ±1 · MAE |
|---|---|---|
| `claude-sonnet-5-5` | 70% · 100% · 0.3 | 80% · 100% · 0.2 |
| `gemini-3.8-flash` | 80% · 100% · 0.2 | 100% · 100% · 0.0 |

Caveats: 10 answers, one labeller, and the pre-fill was drafted by Claude, so agreement with the Claude judge is not independent evidence. The earlier blind-labelling sheet for run 3 ([`evals/manual_labels.csv`](evals/manual_labels.csv), guide [`evals/LABELING.md`](evals/LABELING.md)) was not filled; its run-3 judges are kept as history (Claude 3.6 / 3.9, Gemini 3.9 / 5.0 under `judge-v2` on cited excerpts).

### Black-box run against the container

The 10 challenge requests sent over HTTP to `docker compose up` (full mode, `gemini-3.5-flash-lite`) with `python3 scripts/run_scenarios.py --out …`. Every response is saved in [`evals/results/container-scenarios-full.jsonl`](evals/results/container-scenarios-full.jsonl) and the `/metrics` counters after the run in [`container-metrics-after-scenarios.txt`](evals/results/container-metrics-after-scenarios.txt).

| # | Route | Tools | Sources | Latency |
|---|---|---|---|---|
| 1 | guard > router > knowledge > verifier > knowledge > verifier > synthesizer | — | 4 | 9.6 s |
| 2 | guard > router > knowledge > synthesizer | get_weather | 1 | 8.0 s |
| 3 | guard > router > support > knowledge > verifier > synthesizer | get_receivables | 1 | 30.0 s |
| 4 | guard > router > knowledge > verifier > synthesizer | — | 1 | 2.7 s |
| 5 | guard > router > support > knowledge > verifier > synthesizer | get_terminal_status | 2 | 9.6 s |
| 6 | guard > router > knowledge > verifier > synthesizer | — | 3 | 3.2 s |
| 7 | guard > router > knowledge > synthesizer | get_exchange_rate | 1 | 7.4 s |
| 8 | guard > router > support > knowledge > verifier > synthesizer | get_transactions | 2 | 36.1 s |
| 9 | guard > router > knowledge > verifier > synthesizer | — | 1 | 4.1 s |
| 10 | guard > router > knowledge > verifier > synthesizer | — | 1 | 7.9 s |

All 10 answered in full mode, no handoff, no fallback (`getnet_llm_fallbacks_total 0`); median 7.9 s, max 36.1 s. S01 needed one verifier retry. S08 now carries the official ADQ 1-50 steps after the account facts. S04 still says the sources do not cover the general case (run of 2026-12-13 22:49, leaky prompts and knowledge-v4; S04 passes with knowledge-v6).


### Cost per question

Measured from the `request_done` logs of the 10 challenge scenarios against the container ([`evals/results/container-request-logs.jsonl`](evals/results/container-request-logs.jsonl)): **3.9 LLM calls, 7,220 input and 320 output tokens per question on average** (max: S01 with 14,444 / 605, router + knowledge + verifier twice + synthesizer). Prices from the official [Gemini API pricing page](https://aistudio.google.com/docs/pricing), read on 2026-12-13; computation in [`evals/results/cost-per-question.json`](evals/results/cost-per-question.json).

| Model / tier | Price per 1M tokens (in / out) | Mean per question | Max per question | Per 1,000 questions |
|---|---|---|---|---|
| `gemini-3.5-flash-lite`, **free tier** (default) | free | **US$ 0** | US$ 0 | US$ 0, but capped at 500 requests/day for the model (≈ 128 questions/day at 3.9 calls each; limit seen as HTTP 429 on 2026-12-13) |
| `gemini-3.5-flash-lite`, paid tier | US$ 0.30 / 2.50 | **US$ 0.0030** | US$ 0.0059 | **US$ 2.97** |
| `gemini-3.8-flash`, paid (until 2026-12-31) | US$ 0.75 / 3.75 | US$ 0.0066 | US$ 0.0131 | US$ 6.62 |
| `gemini-3.8-flash`, paid (from 2027-01-01) | US$ 1.50 / 7.50 | US$ 0.0132 | US$ 0.0262 | US$ 13.23 |

Assumptions: token counts are those reported by the provider's OpenAI-compatible `usage` field (whether thinking tokens are included in it was not verified); web tools and embeddings are free (keyless APIs, local model); guard-blocked messages cost nothing (no LLM call). Set `LLM_PRICE_IN_PER_MTOK` / `LLM_PRICE_OUT_PER_MTOK` and the per-request `cost_usd` appears in the logs. Cheapest lever: the verifier and the second knowledge call on retries are about a third of the tokens on hard questions.

### Ablations: verifier and the plan's second step, with and without

Same code, same model (`gemini-3.5-flash-lite`), one recorded run per variant (`abl-with`, `abl-noverifier`, `abl-noreplan`; see the recordings table for where they replay); switches `ABLATION_NO_VERIFIER=1` / `ABLATION_NO_REPLAN=1` exist only for measurement (`test_ablation_switches_remove_the_verifier_and_the_second_specialist`). The system does not replan with a model: the router decides a plan of up to two steps and the graph executes it; `ABLATION_NO_REPLAN` (historical name) switches off the **second plan step**.

| Piece | Cases | With | Without | Reading |
|---|---|---|---|---|
| **Second plan step** (Support → Knowledge / Knowledge → Support) | S03, S05, S08, M01, M02 (need both specialists) | **5/5** | **0/5** | Without it the account answer arrives without the official explanation and its source |
| **Verifier** | S01–S10, code-graded pass@1 | **8/10** | **6/10** | One run, n = 10: within noise |
| Verifier, LLM judge | S01–S10, mean correctness / groundedness (1–5) | 4.4 / 5.0 | 4.3 / 5.0 | No measurable difference in groundedness on this set; the judge is the same family as the generator |

Honest reading: executing the plan's second step is what makes multi-part questions work; the verifier's benefit is **not demonstrated** at this sample size (the rejected-twice handoff on S01 in earlier runs is its visible cost). Results: [`e2e-abl-*.json`](evals/results/), [`judge-e2e-abl-*.json`](evals/results/).

### Sealed test set

[`evals/sealed_test.jsonl`](evals/sealed_test.jsonl): 10 new cases (product, account, web, cross-merchant, injection; EN and PT), committed alone in `a6370e6` **before its first run** and never used for tuning. Result (`gemini-3.5-flash-lite`, recorded as `sealed1`, replayable at commit `f5ae2a3` only): **pass@1 9/10 = 0.90** ([`e2e-sealed1-…json`](evals/results/)). The failure, T02 (chargeback deadline), has the right answer ("12 calendar days from the notification") but **no `[n]` citation, so no source was attached** — the same pattern as S03/S08 in the pass^3 run.

**Recorded again with the clean prompts** (`sealed2`, knowledge-v5, replayable at commit `aa0dc8d` on any machine): **pass@1 9/10 = 0.90** ([`e2e-sealed2-…json`](evals/results/)). T02 fails again, differently: this time the answer is a handoff to a human ("I'm forwarding your request…") instead of the answer without citation. **With the leak-free prompts** (`sealed3`, replayable at HEAD): **pass@1 9/10 = 0.90** ([`e2e-sealed3-…json`](evals/results/)), and T02 is again a handoff. Not tuned on: the sealed set stays a test set, and T02 is reported, not fixed from it.

### Reproducing the real-model run without a key (record / replay)

`uv run python -m evals.run_eval --record NAME` records every LLM call and every live web-tool call of an evaluation run into [`evals/recordings/`](evals/recordings/) and pins the business date; `--replay NAME` re-runs the same evaluation **offline, without any key**, serving the recorded responses in order, and fails on any call that was not recorded (miss) or any case whose answer or verdict differs (diff). Implementation: [`app/llm/recording.py`](app/llm/recording.py); tests: [`tests/unit/test_recording.py`](tests/unit/test_recording.py).

Recordings (each valid for the code of the commit that made it; a prompt or tool change makes later replays miss, which the replay reports):

| Recording | Run | Replay without a key |
|---|---|---|
| `run4` | 37 cases, pass@1 32/37 = 0.865, 111 calls, leaky prompts | **replayable at commit `41b47c2` only** (0 misses, 0 diffs there); on later commits it misses, because the write action changed the Support prompt |
| `sealed1` | sealed set, 9/10, 35 calls, leaky prompts | **replayable at commit `f5ae2a3` only** (0 misses, 0 diffs there; `--dataset evals/sealed_test.jsonl`) |
| `run5` | 37 cases, first leak fix (knowledge-v5), pass@1 35/37 = 0.946, 126 entries | replayable at commit `aa0dc8d` on any machine (0 misses, 0 diffs there) |
| `sealed2` | sealed set, clean prompts (knowledge-v5), 9/10, 36 entries | replayable at commit `aa0dc8d` on any machine (0 misses, 0 diffs there; `--dataset evals/sealed_test.jsonl`) |
| `abl-with`, `abl-noverifier`, `abl-noreplan` | ablations | replayable at commits `670f069`–`05a1c1a` (same prompts and tools; 0 misses, 0 diffs checked at `18ffee7`) |
| `pass3` | 10 scenarios × 3, pass^3 7/10, 117 calls, leaky prompts | replayable at commits up to `05a1c1a` (0 misses, 0 diffs there) |
| `pass3v2`, `pass3v2-flash38` | 10 scenarios × 3, pass^3 9/10 on both models | replayable at commit `0da0f62` on the recording machine (macOS arm64) only: retrieval ties then broke differently on Linux |
| `pass3v3-flash38` | same, `gemini-3.8-flash`, pass^3 8/10, 144 entries | replayable at commit `aa0dc8d` on any machine |
| `pass3v3` | 10 scenarios × 3, knowledge-v5, pass^3 7/10, 146 entries, `gemini-3.5-flash-lite` | replayable at commit `aa0dc8d` on any machine (0 misses, 0 diffs there) |
| `pass3v5` | 10 scenarios × 3, knowledge-v7 (reverted), pass^3 9/10, 142 entries | replayable at commit `3066c67` |
| `pass3v4-flash38` | same, knowledge-v6, `gemini-3.8-flash`, pass^3 10/10, 141 entries | replayable at commit `7f43bce` on any machine |
| `pass3v4` | 10 scenarios × 3, knowledge-v6, pass^3 9/10, 142 entries, `gemini-3.5-flash-lite` | replayable at commit `7f43bce` on any machine |
| `run6` | 37 cases, leak-free prompts, pass@1 34/37 = 0.919, 127 entries | replayable at HEAD on any machine (0 misses, 0 diffs) |
| `sealed3` | sealed set, leak-free prompts, 9/10, 37 entries | replayable at HEAD on any machine (0 misses, 0 diffs; `--dataset evals/sealed_test.jsonl`) |
| `pass3v6-flash38`, `pass3v6-hydrogen` | same scenarios, `gemini-3.8-flash` (10/10) and `gemini-4-hydrogen` (9/10), 150 entries each | replayable at HEAD on any machine (0 misses, 0 diffs) |
| **`pass3v6`** | 10 scenarios × 3, leak-free prompts, pass^3 9/10, 150 entries (LLM calls, web tools, query embeddings), `gemini-3.5-flash-lite` | **replayable at HEAD on any machine** (0 misses, 0 diffs); CI replays it on every push, and `test_ci_recording_matches_the_current_prompts_and_tools` fails if a prompt, a tool schema or the dataset changes without recording again (`make record`) |

## Failure analysis

Every case that failed in an evaluation run, plus the judge's low scores and the held-out retrieval miss. Runs: 1 = baseline, 2 = after eval-driven fixes, 3 = verifier-v2; J = LLM judge on run 3 (correctness ≤ 3); H = held-out retrieval.

| Case | Failed in | Symptom | Root cause | Status / what would fix it |
|---|---|---|---|---|
| S05 machine won't connect | 1 | Answered with generic steps; never looked at the merchant's machine | Router classified a problem with the merchant's own machine as a product question | **Fixed** (router-v4: own machine or sale problems are account + product); passes in runs 2–3 and in the container |
| S08 decline error | 1, 3, J=3 | Run 1: wrong tool. Run 3: account facts right, then "could not confirm" for the code. Judge: official steps missing | Run 1: Support picked `get_terminal_status`. Run 3: **bug in `followup_for`**: results were indexed by tool name, so the second `get_transactions` call (today, empty) overwrote the first (yesterday, ADQ 1-50); the follow-up lost the code and Knowledge never searched for the error page | Run 1 **fixed** (support-v2). Run 3 **fixed**: results are read in order across every call; two regression tests reproduce the two-call case |
| M02 decline (PT) | 1 | Cited other error codes' pages | **Bug**: with account + product intents the follow-up used the generic product query instead of the error code found in the data | **Fixed** (follow-up prefers facts from the data; unit test) |
| S01 Clássica vs Smart | 2, J=1 | Run 2: verifier rejected a correct answer twice → handoff. Run 3 judge: "claims the sources do not contain prices or features" | No page compares the two machines; facts are spread over a blog post, the PJ terms and a help page. Run 2 rejection was a cross-language false negative of the verifier | Verifier false negative **fixed** (verifier-v2). Remaining: retrieve the PJ terms chunk (prices) more reliably, e.g. a reranker or one retrieval per product name; the answer still varies between runs |
| S04 Pix without a bank account | 1, 2, 3, J=1; pass3 0/3; pass3v2 1/3 (3.8-flash 2/3); **pass3v3 0/3** (3.8-flash 0/3): 3/12 with knowledge-v5; **pass3v4 3/3 (3.8-flash 3/3)** with knowledge-v6; **pass3v6 1/3 (3.8-flash 3/3)** with the leak-free prompts | Partial or "could not confirm"; now names Get Conta but omits that an account of the merchant's choice can also be linked | No sentence states the requirement plainly; the model refused when no sentence repeated the question | Partly fixed: knowledge-v5 answers yes/no questions from what the passages show, and the router adds Getnet's account product to the query. With knowledge-v6 the code checks passed 6 of 6; with the leak-free prompts 4 of 6 (1/3 on the default model), and the Claude judge gives correctness 2/5 on the default model (the answer does not say that an account of the merchant's choice can be linked) |
| S06 / P02 receivables advance | 1, 2, 3 (S06), J=3 (run 3); pass3 0/3; pass3v2 3/3; pass3v3 2/3 (3.8-flash 3/3); pass3v4 3/3 (3.8-flash 3/3); pass3v6 3/3 (3.8-flash 3/3): **23/24** since router-v6 | Cited a blog post or the fees page | The router wrote "antecipação de recebíveis" while the help pages say "antecipação de vendas"; the right page ranked 6th | **Fixed** in router-v6 (help-page wording; the page ranks 1st). S06's expected URL set was not widened |
| S10 WhatsApp + Payment Link | 1 | "citation" failed | Grader: the official discontinuation notice (WhatsApp sales moved to the Payment Link) answers the question but was not in the expected URLs | **Grader fixed** (the only dataset change after seeing results) |
| N01 Bitcoin | 2 | "contains" failed | Grader: correct answer ("the sources do not mention Bitcoin") without the exact phrase checked | Grader limitation, passes in run 3; the judge covers this kind of case better |
| H06 tourists' currency (held-out) | H | English global-site tourism pages ranked first | Glossary path has no term for "own currency"; `/en` pages match the English query better than Portuguese ones | Not tuned on purpose. In full mode the router's rewrite adds "conversor de moedas"; for the degraded path, a glossary term or a small penalty for `/en` pages on Brazilian merchant questions |
| H09 reconciliation (held-out) | H | English global-site pages and generic sales-status pages ranked first | "reconcile my card sales" shares no term with "conciliador" in the glossary path | Not tuned (held-out). Candidate fix, to be measured on the tuning set first: map "reconcile/reconciliation" to "conciliação/conciliador" |
| H15 anti-fraud (held-out) | H | `/en` online-payments pages ranked first | The English query matches the global site better than the Brazilian anti-fraud page | Not tuned. Candidate fix: a small penalty for `/en` pages on Brazilian merchant questions, measured on the tuning set |

Patterns: the system **does not invent** (Gemini-judge groundedness 5.0 everywhere; Claude judge 4.7 on the default model, 4.1 on 3.8 Flash and 4.3 on Hydrogen in `pass3v6`); it fails by **under-answering** (refusing or dropping a part) and by **retrieval ranking** on two topics. Both are measurable with the existing evals, and pass^3 would show how much is variance.

## Observability and production monitoring

**Prometheus `/metrics`** (operator key, scrape with the `X-API-Key` header), five counters, a latency histogram and time per node ([`app/metrics.py`](app/metrics.py), [`tests/api/test_metrics.py`](tests/api/test_metrics.py)):

| Counter | Labels | What it shows |
|---|---|---|
| `getnet_requests_total` | `mode` (full, degraded) | Traffic and how much of it ran without the LLM |
| `getnet_blocked_total` | `reason` (prompt_injection, sql_injection, guard_error) | Attacks stopped by the guard |
| `getnet_handoffs_total` | `reason` (requested_by_merchant, fraud_or_chargeback, low_confidence, unverified_answer) | Load on human operators and why |
| `getnet_llm_fallbacks_total` | — | LLM failures absorbed by the degraded graph |
| `getnet_tool_calls_total` | `tool` | Which merchant data is being read |
| `getnet_request_seconds` (histogram) | `le` = 0.5, 1, 2, 5, 10, 20, 40, +Inf | Request latency distribution (p95 from the buckets) |
| `getnet_node_seconds_total` | `node` | Time spent in each graph node (where latency goes) |

**Implemented**: one JSON log line per graph node (duration, trace id) and per request (route, tools, block reason, LLM calls, tokens, estimated cost from configured prices, prompt versions, latency, mode), with `merchant_ref` instead of the user id; `trace_id` returned to the client; `security_event` lines for blocked messages and dropped identity arguments; `/health` and `/ready` (reports the mode and index size); `/metrics` above.

**Proposed for production** (not built here):

| Signal | Why | Alert |
|---|---|---|
| Handoff rate, verifier rejection rate | Quality drift and retrieval gaps | > 2× the 7-day baseline |
| Degraded-mode rate | Provider outage or quota | > 5% of requests in 10 min |
| `security_event` rate by type | Attacks or a broken guard | spike or zero for a day |
| p95 latency, cost per request | Capacity and budget | p95 > 15 s; cost/day above budget |
| Nightly eval pass@1 | Regressions from prompt, model or content changes | drop > 5 points blocks the release |

Plus OpenTelemetry export of the node spans to the company's tracing stack, a weekly human review of a sample of answered and escalated conversations, and versioned prompts (already logged with every request) so any answer can be traced to the exact prompt that produced it.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `LLM_PROVIDER` | empty (`gemini` in `.env.example`) | `gemini` (tested), `openai`, `groq`, `openrouter` (OpenAI-compatible endpoints, not run); `anthropic` is listed but rejected by current Claude models (see the pass^3 table) |
| `LLM_API_KEY` | empty | If any of the three LLM variables is empty the service runs in degraded mode (`/ready` and every response say so) |
| `LLM_MODEL` | empty (`gemini-3.5-flash-lite` in `.env.example`) | Chosen over `gemini-3.8-flash` and `gemini-4-hydrogen`: pass^3 9/10 vs 10/10 and 9/10, p50 3.6 s vs 16.2 s and 21.9 s, US$ 0.0030 vs 0.0070 and 0.0153 per question (`pass3v6`; see [Model choice](#model-choice)) |
| `LLM_FALLBACK_PROVIDER` / `_API_KEY` / `_MODEL` | empty | Second provider tried before degraded mode |
| `RATE_LIMIT_PER_MIN` | `120` | Requests per minute per API key on `/chat`, operator endpoints and `/metrics` (token bucket, in memory; 429 with `Retry-After`); `0` disables. Operators share one key and therefore one bucket |
| `AUTH_FAIL_PER_MIN` | `20` | Failed authentications (401) per minute per client IP before 429; `0` disables. Known limits: behind a proxy all clients share its IP and would be blocked together (production would read a trusted `X-Forwarded-For`); a blocked IP gets 429 even with a valid key |
| `TAVILY_API_KEY` | empty | General web search; DuckDuckGo when empty |
| `LOG_HMAC_SECRET` | `change-me` | Secret for `merchant_ref`; in full mode the default value is logged as `security_event` at start and listed in `/ready` → `warnings` (ids are few, so a public secret makes the pseudonym reversible) |
| `LLM_PRICE_IN_PER_MTOK`, `LLM_PRICE_OUT_PER_MTOK` | `0` | Cost estimate in logs |

Rebuild the knowledge base: `make crawl && make index`.

## Spec-driven development timeline

The spec (constitution, spec with acceptance criteria, plan, tasks) was the first commit and is kept in sync with the code: changes made while building are listed in [Deviations, as built](specs/001-multi-agent-support/spec.md#deviations-as-built); failing security tests came before the implementation; each task is one commit. Generated with `python3 scripts/sdd_timeline.py`:

| # | Time | +min | Phase | Commit |
|---|---|---|---|---|
| 1 | 20:51 | 0 | spec | `3679c7d` docs(spec): constitution, spec, plan and tasks for multi-agent support |
| 2 | 20:54 | 2 | setup | `fc0e8bf` chore(scaffold): project layout, lockfile, typed graph state and LLM interface |
| 3 | 20:56 | 5 | setup | `0ce04cb` chore(security): gitleaks secret scan in a pre-push hook |
| 4 | 21:23 | 31 | data prep | `ea650ff` chore(data): crawl Getnet pages and build the hybrid index |
| 5 | 21:24 | 32 | tests | `9404e28` test(evals): evaluation dataset with 37 cases and integrity checks |
| 6 | 21:25 | 34 | tests | `257e0d1` test(security): failing tests for auth, identity, guard, privacy and SQL injection **[core-start]** |
| 7 | 21:30 | 38 | build | `f99e18a` feat(rag): hybrid retrieval with RRF, Portuguese query and error-code boost (T06) |
| 8 | 21:32 | 40 | build | `9de326f` feat(support): seeded merchant data and support tools without identity params (T07) |
| 9 | 21:33 | 42 | build | `2c16ce8` feat(web): weather, exchange rate and web search tools with fallbacks (T08) |
| 10 | 21:36 | 44 | build | `6d940ec` feat(agents): router, knowledge, support and synthesizer with prompt contracts (T09) |
| 11 | 21:42 | 50 | build | `d0645ab` feat(api): LangGraph orchestration and POST /chat (T10) |
| 12 | 21:52 | 61 | build | `a0781b3` feat(docker): image with index and embedding model baked in, compose up (T11) **[core-end]** |
| 13 | 21:53 | 61 | fix | `9f2d471` fix(evals): write core-end smoke evidence as one JSON response per line |
| 14 | 21:55 | 63 | build | `14be7ff` feat(auth): API keys, identity check and demo keys (T12) |
| 15 | 21:56 | 64 | build | `1683cad` feat(guard): deterministic guard node that masks PII and fails closed (T13) |
| 16 | 21:56 | 65 | build | `238562f` feat(memory): conversation memory owned by the merchant (T16) |
| 17 | 21:57 | 66 | build | `dec700e` feat(observability): JSON logs per node and per request, pseudonymous ids (T18) |
| 18 | 21:58 | 66 | tests | `cbbbaa1` test(integration): every path through the compiled graph (T03) |
| 19 | 21:59 | 68 | build | `47007c4` feat(verifier): independent fact check of RAG answers with one retry (T14) |
| 20 | 22:01 | 69 | build | `96e39a3` feat(degraded): answers without any LLM key or when every provider fails (T26, T15) |
| 21 | 22:02 | 70 | build | `2c8341c` feat(handoff): persistent tickets, paused conversation and operator reply (T17) |
| 22 | 22:03 | 72 | ci | `7945734` ci: lint, offline tests, secret scan, image build and keyless smoke test (T21) |
| 23 | 22:04 | 72 | setup | `e30f9c0` chore(security): allowlist the documented demo API keys in gitleaks |
| 24 | 22:13 | 81 | tests | `db90809` test(evals): end-to-end evaluation with Gemini and eval-driven fixes (T20) |
| 25 | 22:20 | 89 | tests | `29d2742` test(evals): run 2 after the eval-driven fixes: pass@1 32/37 = 0.865 |
| 26 | 22:20 | 89 | docs | `7449bfa` docs(readme): quick start, requirements to evidence, architecture, RAG, security and governance, testing, evaluation, observability, SDD timeline (T22, T19) |
| 27 | 22:35 | 104 | tests | `a28c0ca` test(evals): verifier-v2 and run 3: pass@1 34/37 = 0.919; clean-clone test passed (T23) |
| 28 | 22:41 | 109 | spec | `1974c97` docs(spec): align spec, plan and tasks with the status-based handoff pause |
| 29 | 22:45 | 113 | tests | `26d09e6` test(evals): LLM judge of correctness and groundedness on the 10 scenarios |
| 30 | 22:45 | 113 | tests | `898c351` test(rag): 8 held-out retrieval queries reported separately |
| 31 | 22:45 | 113 | ci | `464dcfb` ci: eval gate on the 37 dataset cases in degraded mode |
| 32 | 22:45 | 113 | build | `55ae0f8` feat(observability): /metrics with five Prometheus counters |
| 33 | 22:49 | 117 | tests | `2a6519d` test(e2e): the 10 challenge scenarios against the container, outputs saved |
| 34 | 22:49 | 118 | docs | `dec646e` docs(readme): failure analysis of every failed eval case |
| 35 | 22:50 | 118 | docs | `3a9cec3` docs(readme): threat model (IDOR, prompt injection, PII, SQL, quota, provider down) |
| 36 | 22:51 | 119 | docs | `33be434` docs(readme): measured cost per question, free and paid tiers |
| 37 | 23:23 | 151 | fix | `8826f0c` fix(support): keep findings from every tool call when a tool runs twice |
| 38 | 23:24 | 152 | docs | `a003b40` docs(readme): every number matches a file or a test |
| 39 | 23:25 | 153 | fix | `365a937` fix(memory): send operator replies to the LLM as assistant turns |
| 40 | 23:25 | 154 | build | `c6c7f64` feat(memory): conversation history reaches Knowledge and the Synthesizer |
| 41 | 23:26 | 155 | build | `0d32d1f` feat(guard): normalized matching, wider injection patterns, CNPJ/e-mail/phone masking |
| 42 | 23:27 | 155 | fix | `84eb75c` fix(support,escalation): enforce the 4-call cap per batch; keep Support's answer on handoff |
| 43 | 23:28 | 156 | build | `42d9539` feat(prompts): examples for Support and Synthesizer; Knowledge refusal detected by code |
| 44 | 23:30 | 158 | build | `4c69eac` feat(graph): respect the router's plan; Knowledge -> Support hop decided in code |
| 45 | 00:03 | 191 | tests | `22765dd` test(evals): held-out retrieval with the router's query; pass^3 attempt invalid (free-tier quota) |
| 46 | 00:04 | 193 | spec | `24c7db4` docs(spec): collaboration rule matches the graph (router plan kept, both hops) |
| 47 | 00:04 | 193 | docs | `8dd9e29` docs(readme): sync timeline |
| 48 | 00:40 | 228 | tests | `900f7b6` test(evals): pass^3 on the 10 challenge scenarios: 5/10 |
| 49 | 00:45 | 234 | tests | `41b47c2` test(evals): record every LLM and web-tool call; replay the real run without a key |
| 50 | 00:47 | 235 | docs | `797b8fe` docs(readme): open with an evaluator guide by criterion and the goals not met |
| 51 | 00:47 | 235 | tests | `a6370e6` test(evals): seal a 10-case test set before running it |
| 52 | 00:48 | 236 | tests | `f5ae2a3` test(evals): sealed test set result: 9/10 |
| 53 | 00:48 | 237 | tests | `d9508c7` test(security): 32 attacks in EN and PT plus 8 benign controls |
| 54 | 00:50 | 238 | build | `a63c6dd` feat(support): receivables advance as a write action behind explicit confirmation |
| 55 | 00:56 | 244 | tests | `670f069` test(evals): ablations of replanning and the verifier |
| 56 | 01:14 | 262 | tests | `18ffee7` test(evals): recorded pass^3 on the 10 challenge scenarios: 7/10; CI replays it |
| 57 | 01:14 | 262 | spec | `a66ae0a` docs(spec): state that the spec reviewer was our own independent agent |
| 58 | 01:16 | 264 | tests | `452b8a6` test(evals): fingerprint of prompts, tool schemas and dataset in every recording |
| 59 | 01:17 | 266 | fix | `2a63a34` fix(support): exact confirmation, no double advance, masked confirmation message |
| 60 | 01:18 | 267 | fix | `715e794` fix: ask for the city, check log extras, SQLite WAL, honest memory label |
| 61 | 01:19 | 267 | docs | `2399f1e` docs(readme): update commit references after rewording a local commit message |
| 62 | 01:21 | 269 | docs | `4b37c33` docs(readme): attack suite split is 19 EN / 13 PT |
| 63 | 01:26 | 274 | build | `9f342ce` feat(handoff): operator ticket detail with reason and masked conversation |
| 64 | 01:27 | 275 | build | `d907246` feat(handoff): atomic operator claim; a second claim or reply gets 409 |
| 65 | 01:28 | 276 | build | `e3dadd4` feat(handoff): deliver the operator's reply to the merchant once |
| 66 | 01:30 | 278 | tests | `19d1dc5` test(security): compromised-model suite: an obedient model still cannot read another merchant |
| 67 | 01:31 | 279 | build | `bf828ee` feat(security): per-key rate limit with 429 and Retry-After |
| 68 | 01:31 | 280 | build | `fe09da6` feat(security): flag the default log HMAC secret in full mode |
| 69 | 01:32 | 280 | fix | `df3fc25` fix(handoff): record who answered; reply, ticket and conversation in one transaction |
| 70 | 01:33 | 281 | build | `fea8237` feat(security): limit failed authentications per client IP |
| 71 | 01:35 | 283 | fix | `6838ecc` fix(handoff): operator id required; deliver the ticket's own reply; concurrency and migration tests |
| 72 | 01:36 | 284 | build | `d3b93c0` feat(observability): request latency histogram and seconds per graph node |
| 73 | 01:36 | 285 | tests | `651034c` test(rag): 12 new held-out retrieval queries, committed before running them |
| 74 | 01:37 | 285 | tests | `692c652` test(rag): extended held-out retrieval result: recall@5 0.85, MRR 0.667 on 20 queries |
| 75 | 01:38 | 286 | tests | `bfd8e7e` test(rag): split the held-out result by query wording |
| 76 | 01:39 | 287 | fix | `90af7b1` fix(observability): count the /chat turns that return before the graph |
| 77 | 01:39 | 287 | tests | `3a9215c` test(rag): 5 off-topic retrieval queries, committed before measuring |
| 78 | 01:39 | 288 | tests | `9b2202b` test(rag): off-topic false-positive rate: 5/5 |
| 79 | 01:40 | 288 | docs | `834627d` docs(readme): describe the mechanism exactly: Escalation is rule-based, hops run the plan's second step |
| 80 | 01:42 | 290 | fix | `38a6a1f` fix(degraded): out of scope when a message has no Getnet or merchant vocabulary |
| 81 | 01:42 | 290 | docs | `168c9c0` docs(readme): call the ablated piece the plan's second step, not replanning |
| 82 | 01:43 | 291 | spec | `fac167f` docs(spec): AC-T1 and a deviation row for the write action; note on the plan's times |
| 83 | 01:43 | 292 | setup | `b452e66` chore(deps): remove the unused langgraph-checkpoint-sqlite and checkpointer parameter |
| 84 | 01:43 | 292 | spec | `1794dc1` docs(spec): justify the write action on its own terms |
| 85 | 01:44 | 293 | fix | `9d0f93e` fix(degraded): own-account phrasings go to Support; invoice questions are in scope |
| 86 | 01:45 | 294 | docs | `451bfee` docs(readme): current judge first (4.4 / 5.0), run-3 judge as history; explain judge vs grader on S06 |
| 87 | 02:23 | 331 | build | `05a1c1a` feat(auth): impossible to miss the API key: explanatory 401, Swagger Authorize, curl first |
| 88 | 02:35 | 344 | fix | `2ea7328` fix(prompts): router uses help-page wording; knowledge answers yes/no from what passages show |
| 89 | 02:39 | 347 | fix | `3518cdf` fix(prompts): no eval question in any prompt; generic yes/no rule; leakage test |
| 90 | 02:43 | 351 | tests | `39781ad` test(evals): pass^3 9/10 after router-v6/knowledge-v5 with leak-free prompts (pass3v2) |
| 91 | 03:00 | 368 | tests | `0da0f62` test(evals): free vs paid model on the 10 scenarios, measured cost; README discloses the leaky prompts |
| 92 | 03:03 | 371 | fix | `81fc785` fix(rag): deterministic embedding rank across CPUs (rounded cosine, index tie-break) |
| 93 | 03:05 | 374 | setup | `b9230fd` chore(evals): REPLAY_DEBUG prints the request of a replay miss; on in CI |
| 94 | 03:10 | 378 | fix | `c63128e` fix(rag): break BM25 and RRF ties by chunk index; snapshot test of the ranking |
| 95 | 03:12 | 381 | fix | `ca8cf2e` fix(rag): cosine in float64 rounded to 3 decimals |
| 96 | 03:17 | 386 | fix | `6d91c5b` fix(evals): recordings store query embeddings; snapshot ranks with stored vectors |
| 97 | 03:41 | 409 | tests | `9051ea8` test(evals): re-record with deterministic retrieval: pass^3 7/10 free, 8/10 paid; README shows the variance |
| 98 | 11:02 | 850 | other | `f04ecbb` style: ruff format readme_sync |
| 99 | 11:02 | 850 | build | `d6e0fbc` feat(evals): judge provider and model are configurable (JUDGE_PROVIDER, JUDGE_MODEL) |
| 100 | 11:08 | 856 | tests | `80e9977` test(evals): Claude judge (another family) on pass3v3 free and paid and run 3, beside the Gemini judge |
| 101 | 11:08 | 857 | build | `165578c` feat(evals): make agreement compares every run-3 judge with the human labels once they are filled |
| 102 | 11:09 | 858 | docs | `bf2277e` docs(evals): measured cost per question and per judged answer; no Claude answer column |
| 103 | 11:15 | 863 | tests | `31de8d6` test(evals): re-record the 37-case eval (run5, 35/37) and the sealed set (sealed2, 9/10) with the clean prompts |
| 104 | 11:25 | 873 | tests | `7ebc77f` test(evals): judge sees the passages and tool results the assistant had; both judges under both protocols |
| 105 | 11:29 | 877 | tests | `aa0dc8d` test(evals): run-3 judges on judge-v2 (cited excerpts); make agreement uses them |
| 106 | 12:25 | 933 | build | `8a2398e` feat(knowledge): support-agent tone (knowledge-v6): direct answer first, then the next step |
| 107 | 12:35 | 943 | docs | `e44aadd` docs(security): map every security test to the OWASP LLM Top 10 (2025) with pytest markers |
| 108 | 13:09 | 977 | tests | `3066c67` test(knowledge): attempt knowledge-v7, one layout for tool answers (value first, source on its own line) |
| 109 | 13:10 | 979 | other | `a17a5f4` revert(knowledge): back to knowledge-v6; CI replays pass3v4 again |
| 110 | 13:12 | 980 | tests | `d015109` test(evals): human check on pass3v4 run 1 vs both judges (make agreement) |
| 111 | 13:15 | 984 | fix | `ad86b5b` fix(api): load the embedder at startup; /ready is 503 until warm; CI measures a cold start without network |
| 112 | 13:19 | 987 | fix | `4807eaf` fix(degraded): answer in the message's language, plain degraded-mode notice, say when another merchant's data was asked |
| 113 | 13:20 | 988 | docs | `3533ff1` docs(readme): model choice table; Gemini 4 Hydrogen not measured (HTTP 402 billing on every Gemini call) |
| 114 | 13:20 | 989 | docs | `b169fcb` docs(readme): evaluator guide rows named after the challenge's areas |
| 115 | 13:23 | 991 | docs | `ecbd6d8` docs: fix the 41 coherence-audit findings (README, spec deviations, plan, research) |
| 116 | 13:24 | 992 | tests | `b182f67` test(docs): README headline numbers and replay commands must match the result files |
| 117 | 13:26 | 995 | docs | `184bad7` docs(readme): clean-clone Docker timings measured on Apple Silicon (build 212 s, ready 38 s, first answer 0.48 s) |
| 118 | 13:31 | 999 | docs | `7f43bce` docs(readme): shorter goals not met; the remaining prompt leak stated; S06 17/18; 61 min from spec to core-end |
| 119 | 13:32 | 1001 | fix | `4e21a9b` fix(prompts): second leak pass: synthesizer, knowledge and support examples use invented products, values, codes and terminals |
| 120 | 13:32 | 1001 | docs | `f47e94a` docs(readme): the prompt leak was fixed in two passes; results before the next recording used leaky examples |

This README commit and later ones follow the table; run the script for the full list.

The core (retrieval, support tools, web tools, agents, graph and API, Docker) is the range between the tags `core-start` and `core-end`: **24 minutes** between the tags' creation times (21:28 → 21:52); 27 minutes between the tagged commits (21:25 → 21:52), since `core-start` points at the last failing-test commit. That is within the 60-minute limit; from the spec commit (`3679c7d`, 20:51) to `core-end` (21:52) it was 61 minutes. Data preparation (crawl and index) happened before `core-start`. Everything after `core-end` (hardening, evaluation, documentation) was done afterwards under the same spec-driven process, largely by Claude Code agents that the author directed and reviewed; every step is a separate commit in the timeline above.

## Design decisions

| Decision | Why | Trade-off |
|---|---|---|
| Routing workflow in LangGraph, not free-form agents | Routing is the documented pattern for support triage (Anthropic, *Building effective agents*); explicit paths are testable and auditable | Less autonomy for open-ended tasks, which this domain does not need |
| Verifier separate from the writer | A separate, skeptical evaluator is more reliable than self-evaluation (Anthropic, *Harness design for long-running apps*) | One extra LLM call per RAG answer |
| Follow-up decided by code from tool results | Predictable collaboration; the LLM cannot loop between agents | New collaboration patterns need a code change |
| Deterministic guard before the LLM | Cannot fail open, no quota, no latency | Patterns miss novel attacks; the router's `is_injection` and the identity design cover that |
| Identity from the key, not from the model | An LLM-chosen identifier is an IDOR / excessive-agency risk (OWASP Top 10 for LLM Applications, LLM06) | — |
| Local embeddings, index in the image | Starts offline, no key needed for retrieval | Larger image (1.6 GB) |
| Provider-agnostic client, free default, degraded mode | Anyone can run it at no cost; outages degrade instead of failing | Free-tier rate limits during heavy evaluation |
| Handoff pause in the conversation status, not `interrupt()` | Same behavior with fewer moving parts (see `research.md`) | Not a LangGraph-native pause |
| SQLite | Zero setup for evaluators | Single instance; Postgres in production |

## Limitations and next steps

- Merchant data is seeded; the repository layer is where real Getnet APIs would plug in.
- API keys stand in for production auth (OAuth/JWT with the merchant from the token).
- No page on the site compares Get Clássica and Get Smart directly, so that answer is assembled from several pages and can vary between runs.
- The evaluation is pass@1 on 37 cases with code-graded checks plus an LLM judge on the 10 challenge scenarios (main judge `claude-sonnet-5-5`, another family, beside a Gemini judge; a small non-blind human check on 10 `pass3v4` answers); S01's answer varies between runs.
- Content freshness: a scheduled re-crawl with a diff report before re-indexing.
- Tracing export (OpenTelemetry) and dashboards are described, not deployed.

## Repository layout

```
app/
  main.py            API: /chat, /conversations/{id}, /operator/tickets, /metrics, /health, /ready
  metrics.py         Prometheus counters
  graph.py           LangGraph wiring
  state.py           typed state and output contracts
  auth.py            API keys and identity check
  observability.py   JSON logs, merchant_ref, node tracing
  clock.py           business date in America/Sao_Paulo
  agents/            guard, router, knowledge, support, verifier, escalation, synthesizer
  prompts/           versioned prompts (one per agent)
  llm/               provider-agnostic client, fake LLM for tests, degraded mode
  tools/             support tools (merchant data), web tools (weather, FX, search)
  rag/               crawl, chunk, index, retrieve, glossary
  data/              SQLite schema, seed, repository (parameterized queries)
data/raw/            crawled pages (committed)
data/index/          chunks, BM25 and embeddings (committed, copied into the image)
evals/               dataset, end-to-end and retrieval evaluation, results
specs/001-…/         spec, plan, tasks, research notes
.specify/memory/     constitution
scripts/             run_scenarios.py (make demo), sdd_timeline.py, readme_sync.py, retrieval_snapshot.py
tests/               unit, integration, api, security, fixtures
```
