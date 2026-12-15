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
- Get Clássica vs Get Smart (S01): the page `nossas-solucoes/pagamentos-presenciais/maquininhas-pessoa-juridica` lists both machines with their rental prices, but retrieval often does not bring that passage, so the answer is assembled from other pages, omits the prices and varies between runs. The gap is in retrieval, not in the site's content.
- The evaluation: a structural regression gate (route, tools, citation, safety) on the 10 challenge scenarios × 5 runs (pass^5 9/10) and on 37 cases, a sealed set used after sealing for diagnosis, a fresh set of 49 cases, 10 multi-turn conversations and an ablation of the plan's second step; answer quality from an LLM judge of another family (`claude-sonnet-5-5`, beside a Gemini judge) and a human check of 20 answers scored blind by the author (one labeller). The structural gate does not measure correctness, and S01 varies between runs.
- Content freshness: a scheduled re-crawl with a diff report before re-indexing.
- Tracing export (OpenTelemetry) and dashboards are described, not deployed.
