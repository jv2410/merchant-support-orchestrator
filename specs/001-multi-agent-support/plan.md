# Plan 001: how we build it

## Stack (versions checked on PyPI, 2026-12-13)

| Part | Choice | Version |
|---|---|---|
| Runtime | Python | 3.12 |
| API | FastAPI + Uvicorn | 0.168.0 / 0.56.0 |
| Contracts | Pydantic | 2.14.4 |
| Orchestration | LangGraph (StateGraph, conditional edges); handoff pause by conversation status (see spec "Deviations") | 1.3.3 |
| LLM client | `openai` SDK against OpenAI-compatible endpoints (Gemini default and tested; OpenAI, Groq, OpenRouter by config, not run; Anthropic needs an adapter — see spec "Deviations") | 3.68.0 |
| Embeddings | fastembed, `paraphrase-multilingual-MiniLM-L12-v2` (`cache_dir` inside the image) | 0.9.1 |
| Lexical | bm25s | 0.3.17 |
| Vectors | numpy matrix in memory + RRF fusion | — |
| Crawl | httpx + trafilatura | 0.29.0 / 2.4.0 |
| Weather / FX | Open-Meteo; AwesomeAPI → Frankfurter | — |
| Web search | Tavily if key, else ddgs | 0.8.5 / 9.16.1 |
| Merchant data | SQLite (seeded, relative dates) | — |
| Tests | pytest | 9.2.0 |
| Packaging | uv with `uv.lock` | — |
| Secret scan | gitleaks (pre-push hook + CI) | pin at T01 |

## Architecture

```
POST /chat ──► auth (X-API-Key → merchant; body user_id must match)
                 │
                 ▼
          ┌─────────────┐  deterministic: mask PII · injection EN/PT/base64 · exception → template
          │   guard     │
          └──────┬──────┘
                 ▼
          ┌─────────────┐  {intents[], confidence, plan[], search_query_pt, entities, is_injection}
          │   router    │  invalid/failed → degraded rules
          └─┬────┬────┬─┘
   product/ │    │    │ human · low confidence · fraud
   web      │    │    ▼
            │    │  ┌────────────┐
            │    │  │ escalation │──► ticket (idempotent) · conversation paused · resumed by operator reply
            │    │  └────────────┘
            │    ▼
            │  ┌───────────┐  bounded tool loop (max 4); may set followup_query
            │  │  support  │──────────────┐
            │  └─────┬─────┘              │ followup_query
            ▼        │                    ▼
      ┌───────────┐  │             ┌───────────┐
      │ knowledge │◄─┼─────────────┤ knowledge │ (same node, run once)
      └─────┬─────┘  │             └───────────┘
            ▼        │
      ┌───────────┐  │   rejects → 1 reformulated retry → else handoff
      │ verifier  │  │
      └─────┬─────┘  │
            └───┬────┘
                ▼
         ┌─────────────┐  LLM only if 2 specialists ran · numbers only from tools/sources
         │ synthesizer │
         └─────────────┘
```

Graph state (typed): `merchant_id` (from auth, never from the LLM), `conversation_id`, `mode`, `message_masked`, `history`, `intents`, `plan`, `search_query_pt`, `entities`, `passages`, `tool_results`, `followup_query`, `draft`, `sources`, `verdict`, `handoff`, `route`, `trace_id`, `usage`.

## Modules

```
app/
  main.py            FastAPI: /chat, /conversations/{id}, /operator/tickets, /operator/tickets/{id}/reply, /health, /ready
  auth.py            API keys (hashed), principal, identity check
  graph.py           StateGraph wiring
  state.py
  agents/            guard.py router.py knowledge.py support.py verifier.py escalation.py synthesizer.py
  prompts/           one .md per agent with a version header
  llm/               base.py (interface), openai_compat.py (JSON repair, retry, fallback), fake.py, degraded.py
  tools/             support_tools.py (receivables, transactions, terminal_status) · web_tools.py (weather, fx, search)
  rag/               crawl.py chunk.py index.py retrieve.py glossary.py
  data/              db.py seed.py repository.py
  observability.py   JSON logs, merchant_ref = HMAC(user_id), token/cost accounting
data/raw/            crawled pages (jsonl, committed)
data/index/          chunks + BM25 + embeddings (committed; rebuilt by `make index`)
evals/               dataset.jsonl run_eval.py results/
tests/               unit/ integration/ api/
scripts/             run_scenarios.py (`make demo`), sdd_timeline.py
```

## Prompt contracts

Each prompt in `app/prompts/<agent>.md` has: role (1 line), inputs, output schema (Pydantic, validated; one repair retry on invalid JSON), hard rules, 3–5 few-shot examples, refusal text, language rule, version header logged with every request.
- **router**: outputs `{intents[], confidence, plan[], search_query_pt, entities{city, date, currency, error_code}, is_injection}`. Few-shots cover the shapes of the 10 scenarios, a two-intent message and an injection. (superseded by the leak fixes 3518cdf and 4e21a9b: examples are now paraphrases about fictional products)
- **knowledge**: answer only from numbered passages; cite `[n]` after each claim; say what the sources do not cover; never state a price or rate without its passage and fetch date.
- **support**: never asks for or accepts an identity; explains tool results in plain language; numbers only from tool output; asks for the error code when none is found; sets `followup_query` when an error code or rule needs the official explanation.
- **verifier**: returns `{grounded, unsupported_claims[]}`; strict; never rewrites.
- **synthesizer**: merges at most 2 drafts, keeps citations, answers in the user's language.

Regression: `test_router_prompt_examples_match_the_output_contract` (tests/unit/test_agents.py) validates every router few-shot example against the output schema; `evals/` measure the real prompts.

## RAG pipeline

1. **Ingest** (`make crawl`, before the core, committed): `https://www.getnet.net/br/sitemap.xml` (primary) plus `https://www.getnet.net/en/sitemap.xml` tagged `locale=en` (the source suggested by the challenge; no boost). Follow redirects, dedupe by final URL. Exclude `-old`, `-copy`, `teste`, `hml`, `/obrigado`, `/error`, `/sucesso`, forms, careers, policies, partner landings. Extract `<main>` text with trafilatura. Store `url, title, section, locale, fetched_at, text` in `data/raw/pages.jsonl`.
2. **Chunk**: ~400 tokens, 60 overlap, split on headings; each chunk prefixed with `title > section`.
3. **Index** (`make index`): normalized embeddings matrix + bm25s index in `data/index/` (committed). The Docker build copies the index and pre-downloads the embedding model into the image.
4. **Retrieve**: BM25 uses `search_query_pt`; embeddings use both the original query and `search_query_pt` (max score). Top 20 each, RRF, boost `/get-ajuda`, top 5 above a threshold (as built: blog ×0.8, k=6, no effective threshold — see spec "Deviations"). In degraded mode the EN→PT glossary (advance→antecipação, installments→parcelas, card machine→maquininha, decline→recusada, deposit→recebimento…) builds the BM25 query.
5. **Generate**: numbered passages, `[n]` citations, answer only from passages.
6. **Verify**: second LLM call returns `{grounded, unsupported_claims[]}`; one reformulated retry; else handoff.

The README shows, with the retrieval eval, that merchant answers come from `/br` and why `/en` alone cannot answer them.

## Merchant data (seed)

Tables: `merchants`, `api_keys`, `terminals`, `transactions`, `receivables`, `conversations`, `messages`, `tickets`. Dates relative to "now".
- `cliente1988`: Get Smart offline since yesterday; one declined sale yesterday with a real code that has an official page; receivables for yesterday's sales.
- `cliente2000`: another merchant (isolation tests).
- `cliente3000`: no sales (empty paths).
- `operator`: operator key.

## Testing strategy

| Layer | What | Network/LLM |
|---|---|---|
| Unit | tools, guard (PII, injection, base64), chunking, RRF, glossary, auth, merchant_ref, prompt fixtures | no |
| Integration (graph) | full graph with scripted fake LLM: each route, Support → Knowledge follow-up, verifier retry, fail-closed, degraded mode, IDOR attempt, pause/resume | no |
| API | contract, 401/403/404, conversation ownership, operator flow | no |
| Eval (on demand) | real LLM over `evals/dataset.jsonl`; results committed in `evals/results/` | yes |
| Smoke | build image, start, `/ready`, one degraded-mode request | no |
| Security | secret scan (gitleaks) on every push and in CI | no |

## Evaluation

Dataset: 10 challenge scenarios + ~25 cases (Portuguese versions, two-intent, prompt injection EN/PT/base64, SQL injection in the message, IDOR, request for personal data, out of scope, no-sales merchant, follow-up in memory).

Metrics, code-graded first, RAG metrics named as in RAGAS and computed in-house:
- routing accuracy (expected vs actual intents);
- context recall@5 and MRR (expected URL among passages); context precision (share of the 5 passages from expected URLs);
- citation validity (every cited URL was retrieved);
- tool correctness (expected tools called, no identity argument);
- faithfulness (unsupported claims per answer, from the verifier/judge) and answer correctness (judge vs reference answer);
- pass@1 on all cases; pass^3 on the 10 scenarios if time allows;
- latency p50/p95 and estimated cost per request.

Judge: a different model family from the generator when a second key is present; otherwise the same family, flagged in the results. Calibration: 10 answers labeled by hand, agreement reported (as built: AI-drafted pre-fill reviewed by the author, not blind — see spec "Deviations"). Results committed with date, model and failures listed.

## Security and governance

One README section, also the security part of the video: identity from auth (never from the LLM), tools without identity parameters, parameterized SQL and no LLM-written SQL, deterministic guard that fails closed, PII masking and pseudonymous logs, conversation ownership, human handoff for fraud/chargeback, secret scan before push and in CI, and what the system refuses to do. Each item links to its test and eval cases.

## Observability

Implemented: JSON logs per step, `trace_id` returned to the client, tokens/cost per request, prompt version, `security_event` records.
Described in README: dashboards (handoff rate, verifier rejection rate, degraded-mode rate, p95 latency, cost/day, eval drift), alerts, weekly human review sample, OpenTelemetry export as next step.

## Technical risks and how we handle them

- **Handoff pause**: originally `interrupt()` with a checkpointer; replaced by a status-based pause because a resumed node re-runs and a new merchant message in an interrupted thread is not a resume (see spec "Deviations, as built"). Tickets are idempotent per turn.
- **fastembed model download**: set `cache_dir` in the image at build time; never download at runtime.
- **Structured output through the OpenAI-compatible Gemini endpoint**: JSON mode + Pydantic validation + one repair call; on failure, degraded rules.
- **Free-tier limits** (not published per model): evals run serially with backoff; cache demo answers before recording.

## Time budget and screen-time rule

The 60-minute core is measured from tag `core-start` to tag `core-end` and covers only: router (structured output) + knowledge (hybrid retrieval over the committed index) + support (2 tools) + weather/FX tools + `POST /chat` + Dockerfile. The crawl and index are data preparation done before `core-start` and committed separately. The README reports the real measured time, even if over 60 minutes, and lists what was moved out of the core.

Commit order: `docs(spec)` → `chore(data)` crawl + index → `test` (failing tests for AC-S1/S2/S4/S5) → tag `core-start` → `feat(core)` → tag `core-end` → one `feat(...)` per hardening item → `test(evals)` results → `docs(readme)`. No squash. The README has an "SDD timeline" table generated from `git log`.
