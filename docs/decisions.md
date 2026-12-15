# Design decisions and limitations

[← README](../README.md)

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
- `LOW_CONFIDENCE = 0.4` (below it the router's classification goes to a human) compares the confidence the LLM declares about itself; it was not calibrated against real outcomes.
- API keys stand in for production auth (OAuth/JWT with the merchant from the token).
- No page on the site compares Get Clássica and Get Smart directly, so that answer is assembled from several pages and can vary between runs.
- The evaluation is pass@1 on 37 cases with code-graded checks plus an LLM judge on the 10 challenge scenarios (main judge `claude-sonnet-5-5`, another family, beside a Gemini judge; a human check of 20 answers scored blind by the author, one labeller); S01's answer varies between runs.
- Content freshness: a scheduled re-crawl with a diff report before re-indexing.
- Tracing export (OpenTelemetry) and dashboards are described, not deployed.
