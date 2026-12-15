# Architecture details

[← README](../README.md)

## Example response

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

## Life of a request

1. **API**: the `X-API-Key` is resolved (keys stored hashed). 401 if missing or invalid; 403 `identity_mismatch` if the body's `user_id` is another merchant. The merchant id in the graph state comes from the key.
2. **Memory**: the conversation is loaded (or created) and must belong to the merchant (404 otherwise). The last 3 exchanges go as context to the Router, Knowledge, Support and Synthesizer (the verifier judges only the draft against its passages, on purpose). If the conversation is waiting for a human, no agent runs.
3. **Guard**: masks CPF, CNPJ, card numbers, e-mails and phones; blocks prompt injection (English, Portuguese, base64, on normalized text) and SQL injection payloads. The raw message is dropped here.
4. **Router**: one structured call returns intents, a plan, a Portuguese search query, entities (city, date, currency, error code), language and an injection flag. Code enforces the collaboration rule.
5. **Specialists** run as planned (see diagram); the verifier checks RAG answers.
6. **Synthesizer** returns one answer in the merchant's language with cited sources.
7. **Logs**: one JSON line per node and one per request, with a pseudonymous merchant ref.

If the LLM fails after retries and the provider fallback, the same request is rerun on the degraded graph, so the merchant gets a safe answer instead of an error.

## Observability and production monitoring

**Prometheus `/metrics`** (operator key, scrape with the `X-API-Key` header), nine counters (four of them answer-quality signals: verifier rejections, refusals by reason, account answers without data, error-code explanations replaced), a latency histogram and time per node ([`app/metrics.py`](../app/metrics.py), [`tests/api/test_metrics.py`](../tests/api/test_metrics.py)):

**Alert rules** in [`deploy/alerts.yml`](../deploy/alerts.yml): LLM fallbacks above 5% of requests, every answer in degraded mode for 15 min (no key, revoked key or billing stopped), p95 latency above 20 s, handoffs above 15% of requests, more than 20 guard blocks in 5 min, and no traffic at an hour that had traffic the day before. Thresholds are starting points for a pilot, not tuned on production traffic; `test_alert_rules_use_only_exposed_metrics_and_labels` keeps them in line with `/metrics`.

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
