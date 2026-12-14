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


## Current results

Leak-free prompts, current code, `gemini-3.5-flash-lite` (the default) unless stated. Every number comes from a committed file in [`evals/results/`](evals/results/); details in [docs/evaluation.md](docs/evaluation.md).

| Measure | Result | File |
|---|---|---|
| pass^3 on the 10 challenge scenarios (passes in all 3 runs) | **9/10** (S04 2/3); `gemini-3.8-flash` 8/10; `gemini-4-hydrogen` 9/10 (measured on the previous code, `pass3v6`) | `e2e-pass3v7-*.json` (CI replays `pass3v7` without a key) |
| 37-case code-graded eval (routing, tools, citations, security) | pass@1 **35/37 = 0.946** (run 7) | `e2e-run7-gemini-3.5-flash-lite.json` |
| Sealed test set, written before its first run (**no longer independent**, see below) | pass@1 9/10 = 0.90 (`sealed4`) | `e2e-sealed4-gemini-3.5-flash-lite.json` |
| Held-out retrieval (never used for tuning) | recall@5 = 0.85, MRR = 0.667 on 20 held-out queries | `retrieval-heldout-2026-12-14.json` |
| Attack suite (EN/PT) + compromised-model suite | 32 attacks + 8 benign controls, all pass; 8 compromised-model cases, no cross-merchant data | [`tests/security/`](tests/security/) |
| LLM judge from another family (`claude-sonnet-5-5`), sees passages + tool results | correctness 4.3 / 5, groundedness 4.5 / 5 | `judge-e2e-pass3v7-…-by-claude-sonnet-5-5-passages-tools-*.json` |
| Latency (full mode, 30 answers) | p50 3.2 s, p95 5.5 s | [`cost-2026-12-14.json`](evals/results/cost-2026-12-14.json) |
| Cost per question at paid-tier price | US$ 0.0029 (free tier: 0) | [`cost-2026-12-14.json`](evals/results/cost-2026-12-14.json) |

61 min from the spec commit to core-end; the core itself (core-start → core-end) took 24 min, after the crawl and the failing security tests. Every later step is a separate commit: [docs/sdd-timeline.md](docs/sdd-timeline.md).

## Goals not met

- **Challenge scenarios are not all reliable:** pass^3 = **9/10** on the default model (8/10 on `gemini-3.8-flash`); identical recordings differ by about ±2. S04 (Pix without a bank account) passes 2 of 3 runs on the default model and 1 of 3 on 3.8 Flash.
- **Evaluation sets were touched:** prompt examples leaked evaluation questions until `4e21a9b` (fixed in two passes, `3518cdf` and `4e21a9b`; every result above was recorded after both, earlier results are history in [docs/evaluation.md](docs/evaluation.md)). The sealed set was used after sealing to diagnose these four bugs (found by an independent human review): citation numbers, account facts flagged as unconfirmed, another machine's error shown as current, and "how do I" answered with yes/no, plus a mixed own/other-merchant request; sealed4 is no longer an independent test. T06 and T08 are only partly fixed in `sealed4` (T06 still adds a sentence about what the pages do not say; T08 states the own-data rule but does not list the merchant's sales).
- **Human check is small and not blind:** Human check: 10 answers labelled from an AI-drafted (Claude) pre-fill, reviewed and corrected by the author against the cited sources; single labeller; not a blind label. The labelled answers are from `pass3v4`, recorded before the second leak fix.
- **Retrieval has no effective relevance threshold:** off-topic questions still get passages. Measured on 20 + 20 queries, a dense cutoff would keep every legitimate query and drop 19 of 20 off-topic ones, but with almost no margin, so it is not enabled; the router's `out_of_scope`, Knowledge's refusal and the degraded-mode vocabulary rule stop them ([measurement](docs/evaluation.md#relevance-threshold-measured-not-enabled)).

## Evaluator guide


| Area | Evidence in this repo | Reproduce | Known limit |
|---|---|---|---|
| Problem fit | Answers grounded in 231 pages of `getnet.net/br`, real Getnet error codes (ADQ 1-50, 1-84), seeded merchant scenarios matching the challenge | `make demo` (10 challenge requests) | Merchant data is seeded, not a real Getnet API |
| Multi-agent orchestration | LangGraph with Router, Knowledge, Support, Escalation; router plan of ≤ 2 specialists kept in order; the graph executes the plan's second step (Support → Knowledge, also triggered by facts in Support's data; Knowledge → Support when the account part is pending) (**ablation: 5/5 with, 0/5 without**); verifier with one retry (ablation: 8/10 vs 6/10, within noise); no model-driven replanning | `uv run pytest tests/integration` | No LLM planner after a specialist's result beyond these two hops |
| RAG pipeline | Hybrid BM25 + multilingual embeddings, RRF, router's Portuguese rewrite; retrieval recall@5 1.00 / MRR 0.869 (tuning set), held-out 0.85 / 0.667 on 20 queries (glossary) and 1.00 / 1.00 on the first 8 with the router's query | `uv run python -m evals.retrieval_eval --heldout [--router]` | Small sets (15 tuning + 20 held-out queries, plus 5 off-topic); `--router` calls the real router, so it needs a key |
| Tools | Three read tools and **one write action behind explicit confirmation** (request a receivables advance: proposed by the tool, executed only by an explicit "yes" in the next turn, once, without the LLM); no identity parameter; arguments validated; 4-call cap; web tools with fallbacks | `uv run pytest tests/api/test_write_action.py tests/unit/test_support_tools.py` | The advance is recorded in the local database, not sent to a real Getnet API |
| Security and guardrails | Identity from a hashed API key (401/403), tools without identity params, deterministic guard on normalized text (EN/PT/base64, SQL), PII masking (CPF, CNPJ, card, e-mail, phone), **32-attack suite + 8 benign controls (all pass), compromised-model suite (8 cases)**, gitleaks in pre-push and CI | `uv run pytest tests/security tests/api/test_auth_identity.py tests/unit/test_guard_privacy.py` | Pattern guard can miss novel phrasings (router `is_injection` is the second layer, only in full mode) |
| Conversation memory | Conversations owned by the merchant (404 for others), last 3 exchanges to Router, Knowledge, Support and Synthesizer, stored masked | `uv run pytest tests/api/test_memory.py` | No summary of long conversations |
| Human handoff | Persistent idempotent ticket, paused conversation, operator endpoints (list, ticket detail with the masked conversation, **atomic claim and reply: a second claim or reply gets 409**), reply shown to the merchant once as `operator_reply` on their next message, conversation resumed in full mode | `uv run pytest tests/api/test_handoff.py` | Status-based pause (no LangGraph interrupt) |
| Evaluation | 37-case code-graded eval, 7 runs (run 7, current code: 35/37, recorded), sealed 10-case test set (9/10; used for diagnosis after sealing), pass^3 9/10 on the 10 scenarios (8/10 paid model; 9/10 Gemini 4 Hydrogen on the previous code), recorded and replayable on any machine, free vs paid model compared, LLM judge with reference answers, held-out retrieval, eval gate in CI, **real run replayable without a key** | `uv run python -m evals.run_eval --replay pass3v7` (offline) | Human check is small and not blind (10 answers, one labeller); main judge from another family (Claude), second judge Gemini |
| Observability | JSON logs per node and per request with `merchant_ref`, tokens, cost, prompt versions; `/metrics` with 5 counters, a request-latency histogram and seconds per graph node; alert rules [`deploy/alerts.yml`](deploy/alerts.yml) and a Grafana dashboard [`deploy/grafana-dashboard.json`](deploy/grafana-dashboard.json) (both checked against `/metrics` by tests, not deployed) | `uv run pytest tests/api/test_metrics.py` | No tracing backend or dashboards deployed |
| Production readiness (Docker, CI) | Docker image with index and model inside, runs without a key (degraded mode), `uv.lock`, CI: lint, tests, gitleaks, image build, smoke, eval gate, replay | `docker compose up --build` then `make demo`. Clean clone, 2026-12-14, Apple Silicon, Colima 4 CPU / 4 GB: build without cache 212 s, `/ready` after 38 s, first product question 0.48 s | 1.6 GB image; SQLite, single instance |
| Engineering decisions | Spec-first with `core-start`/`core-end` tags (24 min core), deviations recorded in the spec, failures analyzed and published with their causes | `python3 scripts/sdd_timeline.py` | Hardening, evals and docs happened after the 60-minute core, in the open |

## More documentation

- [docs/evaluation.md](docs/evaluation.md): eval method, every run and recording, model choice, LLM judges and human check, cost, ablations, sealed set, failure analysis.
- [docs/security.md](docs/security.md): rules and enforcement, threat model, OWASP LLM Top 10 mapping, attack suite.
- [docs/architecture.md](docs/architecture.md): life of a request, observability and monitoring, repository layout.
- [docs/decisions.md](docs/decisions.md): design decisions, limitations and next steps.
- [docs/sdd-timeline.md](docs/sdd-timeline.md): spec-driven development timeline from `git log`.
- [`specs/001-multi-agent-support/`](specs/001-multi-agent-support/): constitution, spec (with deviations as built), plan, tasks, research notes.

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
| `operator-ana`, `operator-bruno` | `demo-key-operator-ana`, `demo-key-operator-bruno` | One key per operator: the key fixes who claims and replies (403 `operator_mismatch` otherwise); every claim, reply and executed write goes to an append-only audit log |
| operator (shared) | `demo-key-operator` | Human operator endpoints; the operator name comes from the body (kept for compatibility) |

The request body is the one in the challenge (`message`, `user_id`) plus an optional `conversation_id`. The `X-API-Key` header is required: `user_id` must match the key (see [security](docs/security.md)). In Swagger (`/docs`), click **Authorize** and paste a demo key.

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

Replay the recorded real-model evaluation (pass^3 on the 10 scenarios) without any key: `uv run python -m evals.run_eval --replay pass3v7` — it must print `0 misses, 0 diffs` (the recording CI replays).

## Requirements → evidence

| Challenge requirement | Where it is | Proof |
|---|---|---|
| ≥ 3 distinct agents + clear communication | Router, Knowledge, Support, Escalation as LangGraph nodes over a typed state ([`app/graph.py`](app/graph.py), [`app/state.py`](app/state.py)) | [`tests/integration/test_graph.py`](tests/integration/test_graph.py) |
| Router decides agent or sequence, manages data flow | Structured output (`RouterDecision`) with a plan of ≤ 2 specialists **in the router's order**, enforced in code ([`app/agents/router.py`](app/agents/router.py), [`app/graph.py`](app/graph.py)); Support → Knowledge and Knowledge → Support as the plan's second step | `test_router_normalizes_the_plan`, `test_router_plan_knowledge_then_support_runs_both_in_that_order`, `test_router_plan_support_then_knowledge_runs_knowledge_without_a_data_followup`, `test_two_intents_run_support_then_knowledge…` |
| Knowledge: RAG over Getnet's site + web search | Hybrid retrieval over 231 crawled pages; weather, FX and web search tools ([`app/agents/knowledge.py`](app/agents/knowledge.py), [`app/tools/web_tools.py`](app/tools/web_tools.py)) | [`evals/results/`](evals/results/): retrieval recall@5 = 1.00, MRR = 0.869; end-to-end pass@1 = 35/37 = 0.946 (run 7) and pass^3 9/10 (`pass3v7`, current code) |
| Support: user data, ≥ 2 tools | `get_receivables`, `get_transactions`, `get_terminal_status` ([`app/tools/support_tools.py`](app/tools/support_tools.py)) | [`tests/unit/test_support_tools.py`](tests/unit/test_support_tools.py) |
| `POST` with `{message, user_id}` → JSON | [`app/main.py`](app/main.py) | [`tests/api/test_chat_flow.py`](tests/api/test_chat_flow.py) |
| Dockerfile / compose | [`Dockerfile`](Dockerfile), [`docker-compose.yml`](docker-compose.yml) | CI job `docker` builds the image, smoke-tests it and runs the eval gate |
| Testing strategy + integration testing | [Testing strategy](#testing-strategy) | 258 tests, offline, in CI |
| Spec-driven development | [`specs/001-multi-agent-support/`](specs/001-multi-agent-support/), [`.specify/memory/constitution.md`](.specify/memory/constitution.md) | [SDD timeline](docs/sdd-timeline.md#spec-driven-development-timeline) from `git log` |
| README: build, configure, run, test, architecture, RAG, LLM tools | This file | — |
| Bonus: 4th agent (human escalation) | [`app/agents/escalation.py`](app/agents/escalation.py), operator endpoints | [`tests/api/test_handoff.py`](tests/api/test_handoff.py) |
| Bonus: guardrails | Deterministic guard node ([`app/agents/guard.py`](app/agents/guard.py)) + router `is_injection` + verifier | [`tests/unit/test_guard_privacy.py`](tests/unit/test_guard_privacy.py), [`tests/unit/test_sql_injection.py`](tests/unit/test_sql_injection.py) |
| Bonus: handoff when not confident | Low router confidence, verifier rejecting twice, fraud/chargeback → ticket | `test_verifier_rejecting_twice_says_not_confirmed_and_hands_off` |
| Bonus: evaluation and observability strategy | [`evals/`](evals/), [`app/observability.py`](app/observability.py) | [Evaluation](docs/evaluation.md#evaluation), [Observability](docs/architecture.md#observability-and-production-monitoring) |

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

**Challenge diagram → this implementation** (Input → Router → specialist agents with tools → Personality → Output):

| Challenge diagram | Here | Code |
|---|---|---|
| Input | `POST /chat {message, user_id}`; the API key fixes the merchant | [`app/main.py`](app/main.py) |
| Router | `router` node: intents, an ordered plan of up to two specialists, Portuguese search query, language | [`app/agents/router.py`](app/agents/router.py), [`app/prompts/router.md`](app/prompts/router.md) |
| Knowledge Agent + Tools | `knowledge` node: retrieval over getnet.net (hybrid BM25 + embeddings), `get_weather`, `get_exchange_rate`, `web_search` | [`app/agents/knowledge.py`](app/agents/knowledge.py), [`app/rag/`](app/rag/), [`app/tools/web_tools.py`](app/tools/web_tools.py) |
| Customer Support Agent + Tools | `support` node: `get_receivables`, `get_transactions`, `get_terminal_status`, `request_receivables_advance` (runs only after an explicit "yes"). An account question answered without any tool call is asked once more to read the data; if it still reads none, the reply says the account could not be checked and offers a human, never an account answer without data | [`app/agents/support.py`](app/agents/support.py), [`app/tools/support_tools.py`](app/tools/support_tools.py) |
| Your Custom Agent + Tools (dashed) | `escalation` node: persistent ticket, paused conversation, operator endpoints (list, detail, claim, reply), audit log | [`app/agents/escalation.py`](app/agents/escalation.py), operator routes in [`app/main.py`](app/main.py) |
| Personality | `synthesizer` node (one reply from the specialists' drafts) and [`app/prompts/personality.md`](app/prompts/personality.md), the shared voice prepended to every prompt whose text reaches the merchant (knowledge, support, synthesizer); fixed answers in code follow the same voice (`tests/unit/test_personality.py`) | [`app/agents/synthesizer.py`](app/agents/synthesizer.py) |
| Output | JSON with answer, sources, route, tools used, handoff, trace id | [`app/main.py`](app/main.py) |
| (added) guard | Runs before any model call: masks personal data, blocks injection and SQL payloads, fails closed. A payments assistant must not depend on the model to refuse | [`app/agents/guard.py`](app/agents/guard.py) |
| (added) verifier | Checks each Knowledge answer against its passages, one retry, then hands off. A separate checker catches unsupported product claims that the writer would not | [`app/agents/verifier.py`](app/agents/verifier.py) |

- **Agents**: Router, Knowledge and Support call the LLM; Escalation is rule-based (it opens the ticket and picks the reason by rules). **Nodes** without an agent role: guard (deterministic), verifier (an independent LLM check), synthesizer (merges two specialist answers; calls the LLM only when two ran).
- **Communication**: a typed shared state passed along explicit conditional edges in a LangGraph `StateGraph`. No agent calls another directly; the graph decides, so every path is testable and visible in `route`.
- **Collaboration**: at most two specialists per request, each at most once, in the order the router planned (`normalize` only drops duplicates and adds Support for account intents or Knowledge for product/web intents). Agents never call each other; the graph decides from state. **Support → Knowledge**: when Support's tool results need an official explanation (an error code, an offline machine, a deposit rule) code sets `followup_query`, or Knowledge runs because the router planned it second. **Knowledge → Support**: after a product answer, the graph runs Support when the router's plan or intents include the account part and Support has not run yet — the second step of the router's plan, executed by code, not a new decision by a model. That is how "my machine shows a decline error" becomes *your sale of R$ 89,90 at 15:12 was declined with ADQ 1-50* plus *what ADQ 1-50 means and how to fix it*, with the official page cited.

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

## Testing strategy

| Layer | What it covers | Network / LLM |
|---|---|---|
| Unit | Tools, guard (PII, injection, base64, SQL), chunking, extraction, retrieval logic, glossary, auth, clock, prompt contracts (router examples validated against the output schema) | none |
| Integration | The compiled graph with a scripted fake LLM: every route, Support → Knowledge follow-up, verifier retry and handoff, degraded mode, blocked messages | none |
| API | Contract, 401 / 403 / 404, memory ownership, operator flow end to end | none |
| Evaluation | The real system against a real LLM on 37 cases ([below](docs/evaluation.md#evaluation)) | yes, on demand |
| Smoke | CI builds the image and calls it without a key | none |
| **Eval gate** | CI runs all 37 eval cases against the container in degraded mode ([`evals/gate.py`](evals/gate.py)); the build fails if any security case fails or routing / tool accuracy drops below 90% | none |

`uv run pytest` runs 258 tests in about a second. The scripted `FakeLLM` ([`app/llm/fake.py`](app/llm/fake.py)) returns queued responses per agent and records what each agent sent, including the tool declarations "on the wire", which is how identity isolation is asserted. Regression is automated: the eval gate runs the full dataset on every push (degraded mode, so it needs no key and is deterministic; local run in [`evals/results/gate-degraded-local.txt`](evals/results/gate-degraded-local.txt): route 100%, tools 100%, no security failure). For comprehensive integration testing in production I would add: contract tests against the real Getnet APIs behind the repository layer, replay of anonymized production conversations as regression cases, and a nightly eval run that blocks a prompt or model change when pass@1 drops.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `LLM_PROVIDER` | empty (`gemini` in `.env.example`) | `gemini` (tested), `openai`, `groq`, `openrouter` (OpenAI-compatible endpoints, not run); `anthropic` is listed but rejected by current Claude models (see the pass^3 table) |
| `LLM_API_KEY` | empty | If any of the three LLM variables is empty the service runs in degraded mode (`/ready` and every response say so) |
| `LLM_MODEL` | empty (`gemini-3.5-flash-lite` in `.env.example`) | Chosen over `gemini-3.8-flash` (pass^3 9/10 vs 8/10, p50 3.2 s vs 13.5 s, US$ 0.0029 vs 0.0072 per question, `pass3v7`) and `gemini-4-hydrogen` (9/10, p50 21.9 s, US$ 0.0153, `pass3v6`; see [Model choice](docs/evaluation.md#model-choice)) |
| `LLM_FALLBACK_PROVIDER` / `_API_KEY` / `_MODEL` | empty | Second provider tried before degraded mode |
| `RATE_LIMIT_PER_MIN` | `120` | Requests per minute per API key on `/chat`, operator endpoints and `/metrics` (token bucket, in memory; 429 with `Retry-After`); `0` disables. Each personal operator key has its own bucket; the shared operator key has one |
| `HANDOFF_TTL_HOURS` | `24` | A ticket nobody answered within this time expires on the merchant's next message: the conversation reopens, the assistant answers again, and the expiry is written to the audit log |
| `AUTH_FAIL_PER_MIN` | `20` | Failed authentications (401) per minute per client IP before 429; `0` disables. Known limits: behind a proxy all clients share its IP and would be blocked together (production would read a trusted `X-Forwarded-For`); a blocked IP gets 429 even with a valid key |
| `TAVILY_API_KEY` | empty | General web search; DuckDuckGo when empty |
| `LOG_HMAC_SECRET` | `change-me` | Secret for `merchant_ref`; in full mode the default value is logged as `security_event` at start and listed in `/ready` → `warnings` (ids are few, so a public secret makes the pseudonym reversible) |
| `LLM_PRICE_IN_PER_MTOK`, `LLM_PRICE_OUT_PER_MTOK` | `0` | Cost estimate in logs |

Rebuild the knowledge base: `make crawl && make index`.
