# Tasks 001

Each task closes with evidence (command + output). ACs refer to `spec.md`.

## Priorities and ship line

- **P0 (must ship, in this order):** T00, T01, T27, T02, T04a, T05, T06–T11, T12, T13, T16, T19, T22, T23, T25.
- **P1 (if P0 is green by 16:00):** T14, T17, T18, T20 (default provider, pass@1), T21, T26.
- **P2 (README "next steps" if not done):** T15 provider fallback chain beyond degraded mode, OpenTelemetry export, pass^3, alternative-provider eval, judge calibration.
- **Rules** (times are from the original plan; the work started at 20:51 on 2026-12-13, so the 16:00/18:00 cut-offs never applied as written): after T11 and after T16 the repo must be shippable (`docker compose up` + README quickstart work). No P1 task starts after 18:00. README and video start at 18:00 no matter what.
- **Never cut:** secret scan before push, identity + auth, fail-closed guard, memory with ownership, published recall@5, lockfile, fresh-clone test, README, video ≤15 min.

## Phase 0: spec and data
- [x] T00 Commit constitution, spec, plan, tasks (`docs(spec): ...`)
- [x] T01 Scaffold: `pyproject.toml`, `uv.lock`, `app/` skeleton, state schema, LLM interface + fake, pytest config
- [x] T27 Secret scan: gitleaks config + git pre-push hook (`make hooks`); verified by a push attempt with a fake secret that fails (AC-S8)
- [x] T05 Crawl `/br` + `/en` → `data/raw/pages.jsonl`; chunk + index build → `data/index/` (`chore(data)`)
- [x] T04a `evals/dataset.jsonl`: ~35 messages with expected route and tools, including SQL injection, prompt injection, IDOR and personal-data requests

## Phase 1: failing tests
- [x] T02 Tests for AC-S1, AC-S2 (no identity param on the wire), AC-S4, AC-S5 (red)

## Phase 2: core (tag `core-start` … `core-end`)
- [x] T06 Retrieval (BM25 on `search_query_pt` + embeddings + RRF) with unit tests
- [x] T07 Seed SQLite + support tools (receivables, transactions, terminal_status)
- [x] T08 Web tools (weather, fx, search) with fallbacks
- [x] T09 Router, Knowledge, Support, Synthesizer + prompts with contracts
- [x] T10 LangGraph wiring + `POST /chat` + `/health` `/ready`
- [x] T11 Dockerfile (index + model in image) + compose; `docker compose up` answers scenarios 1 and 3

## Phase 3: hardening
- [x] T03 Graph integration tests against the real state (routes, follow-up, verifier retry, IDOR, fail-closed)
- [x] T04b Fill expected URLs in the dataset from the crawled pages
- [x] T12 API keys + identity check + injected merchant + demo keys + `make demo` (AC-S1, AC-S2, AC-O4)
- [x] T13 Guard: PII mask, injection EN/PT/base64, exception → template (AC-S3, AC-S4, AC-S5)
- [x] T26 Degraded mode: rule router + glossary, extractive Knowledge, templated tools (AC-O5)
- [x] T14 Verifier with one retry and handoff (AC-G1, AC-G2)
- [x] T15 LLM retry + provider fallback chain (AC-S6)
- [x] T16 Conversation memory with ownership (AC-M1)
- [x] T17 Escalation: idempotent ticket, conversation paused by status, operator reply, resume (AC-H1, AC-H2) — deviation from `interrupt()` recorded in spec.md
- [x] T18 Observability: JSON logs, merchant_ref, tokens/cost, prompt version (AC-O3)

## Phase 4: quality and delivery
- [x] T19 All tests green offline; every AC mapped to a test in the README
- [x] T20 Run evals with the default provider; commit `evals/results/`
- [x] T21 CI: ruff, pytest, gitleaks, docker build, offline smoke
- [x] T22 README: build/config/run/tests, demo keys, architecture, message flow, RAG (ingestion → storage → retrieval → generation), LLM tools (a: tool calling with injected identity and bounded loop; b: how Claude Code was used under SDD, what was rejected or fixed by hand), evals with failures, Security and governance (own section, each item linked to its test), observability, limitations, requirement → evidence, SDD timeline from `git log`
- [x] T23 Fresh clone in an empty folder: `docker compose up` (no key and with key) + `make demo`
- [ ] T24 Independent review against `spec.md` and the challenge requirements checklist
- [ ] T25 Video (≤15 min) + email
