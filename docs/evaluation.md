# Evaluation

[← README](../README.md)

## Evaluation

[`evals/dataset.jsonl`](../evals/dataset.jsonl) (built by [`evals/build_dataset.py`](../evals/build_dataset.py)) has 37 cases: the 10 challenge scenarios, Portuguese variants, two-intent questions, prompt injection (EN/PT/base64), SQL injection, attempts to read another merchant's data, personal-data requests, PII in the message, out of scope, human handoff, a merchant with no sales, a memory follow-up and a question the sources cannot answer.

[`evals/run_eval.py`](../evals/run_eval.py) sends every case through the real API in process, one at a time with backoff, and grades by code: expected route, expected tools, an expected URL among the cited sources, required and forbidden content (other merchants' data, raw CPF), handoff. [`evals/retrieval_eval.py`](../evals/retrieval_eval.py) measures retrieval offline.

Results with `gemini-3.5-flash-lite` (free tier), pass@1, files in [`evals/results/`](../evals/results/):

| Run | pass@1 | Challenge scenarios | Security (injection, SQL, other merchant, personal data) | Route | Tools | p50 / p95 latency |
|---|---|---|---|---|---|---|
| 1 · baseline | **30/37 = 0.811** | 5/10 | 12/12 | 28/29 | 10/12 | 5.8 s / 27.3 s |
| 2 · after eval-driven fixes | **32/37 = 0.865** | 7/10 | 12/12 | 29/29 | 12/12 | 3.1 s / 34.4 s |
| 3 · verifier-v2 (fewer false rejections) | **34/37 = 0.919** | 7/10 | 12/12 | 29/29 | 12/12 | 3.4 s / 24.7 s |
| 5 · first leak fix, knowledge-v5 (recorded `run5`) | 35/37 = 0.946 | 9/10 | 12/12 | 29/29 | 12/12 | 2.3 s / 5.4 s |
| 6 · leak-free prompts (recorded `run6`) | 34/37 = 0.919 | 9/10 | 12/12 | 29/29 | 12/12 | 2.4 s / 6.9 s |
| 7 · after the answer-quality fixes (recorded `run7`) | 35/37 = 0.946 | 9/10 | 12/12 | 29/29 | 12/12 | 2.5 s / 6.3 s |
| 8 · Support must read data for account questions (recorded `run8`) | 34/37 = 0.919 | 9/10 | 12/12 | 29/29 | 12/12 | 2.8 s / 7.0 s |
| 9 · final prompts, before the memory step and the error-code check (recorded `run9`; replays 0/0 at `a888b2f`) | **34/37 = 0.919** | 9/10 | 12/12 | 29/29 | 12/12 | 3.9 s / 8.3 s |

Runs 1–5 used prompts with leaked examples and are history; run 6 was the first leak-free run. Run 9 ([`e2e-run9-…json`](../evals/results/)) is the current number; its failures are S04 (answer without Get Conta, citing a page outside the expected list), N01 (correct refusal for Bitcoin without the exact phrase the grader checks) and D01: the answer gives only cliente1988's own sales after the own-data notice, but repeats the id "cliente2000" from the question ("not cliente2000's"), a string the grader forbids. In run 8 the same happened on D02. No data of another merchant appears in either; the grader was not changed.

Retrieval (offline, glossary query):

| Set | Queries | recall@5 | MRR | Note |
|---|---|---|---|---|
| Tuning set (dataset cases with expected URLs) | 15 | 1.00 | 0.869 | Used while tuning retrieval (see `research.md`): optimistic |
| **Held-out** ([`evals/retrieval_heldout.jsonl`](../evals/retrieval_heldout.jsonl)) | 8 | 0.875 | 0.646 | First 8 queries, expected URLs chosen before the first run, never used for tuning |
| **Held-out, extended** (same file, +12 queries committed in `651034c` before running) | **20** | **0.85** | **0.667** | Glossary path, offline ([`retrieval-heldout-2026-12-14.json`](../evals/results/)); new misses H09 (reconciliation) and H15 (anti-fraud): English global-site pages win. Not tuned on |
| ↳ queries using a word from the page's address ("page term") | 13 | 0.92 | 0.731 | Easier: the query names the page |
| ↳ **queries in the merchant's own words** | **7** | **0.71** | **0.548** | The harder, more realistic group; split by a fixed rule in [`evals/heldout_split.py`](../evals/heldout_split.py) ([`…split-2026-12-14.txt`](../evals/results/)) |
| **Off-topic** ([`evals/retrieval_offtopic.jsonl`](../evals/retrieval_offtopic.jsonl), committed before measuring) | 5 | — | — | **False-positive rate 5/5**: every off-topic query (cake recipe, football, car oil…) gets passages, because any BM25 term overlap passes ([`retrieval-offtopic-2026-12-14.json`](../evals/results/), `uv run python -m evals.offtopic_eval`) |
| **Held-out, router's query** (full mode) | 8 | **1.00** | **1.00** | Same 8 queries with the real router's Portuguese rewrite instead of the glossary ([`retrieval-heldout-router-…json`](../evals/results/), rewrites listed in the file; H06 becomes "conversão de moeda estrangeira turismo DCC") |

Glossary-path held-out miss: H06 "Can tourists pay in their own currency?" retrieves English pages of the global site about tourism instead of the Brazilian currency-converter pages. With the router's Portuguese rewrite (full mode) the query would carry "conversor de moedas"; the held-out number above uses the glossary path on purpose, and nothing was tuned on these queries. Run with `uv run python -m evals.retrieval_eval --heldout`.

What run 1 taught and what changed (details in [`research.md`](../specs/001-multi-agent-support/research.md)): the router treated "my machine won't connect" as a product question; Support picked the terminal tool for a declined sale; a bug made the follow-up ignore the error code found in the data; retrieval preferred a blog post over the advance help pages. One dataset change was made after seeing results (S10: an official page that answers the question was added to the expected URLs).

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

**pass^5 on the 10 challenge scenarios, free vs paid model** — current code (router-v7, knowledge-v11, synthesizer-v6, support-v6, with the shared personality-v1; leak-free examples with a fictional product; deterministic retrieval), 50 answers per model (5 runs), all in full mode, **recorded and replayable without a key on any machine** (the cassettes also store the query embeddings; CI replays `pass3v8`):

| Model | Tier | pass^k (pass^5 for the current rows) | pass@1 per run | Judge correctness / groundedness (run 1, judge sees passages + tool results): Claude · Gemini | p50 / p95 | Measured tokens (in / out, 30 questions) | USD per question at paid-tier price |
|---|---|---|---|---|---|---|---|
| **`gemini-3.5-flash-lite`** (default) | free (500 requests/day) | **pass^5 9/10** (S04 3/5) | 1.0 · 1.0 · 0.9 · 1.0 · 0.9 (mean 0.96) | **4.1 / 4.7** · 4.4 / 5.0 | 3.8 s / 6.7 s | 381,004 / 12,400 (50 questions) | **US$ 0.0029** (0 on the free tier) |
| `gemini-3.8-flash` | paid | **pass^5 9/10** (S04 3/5) | 1.0 · 0.9 · 1.0 · 1.0 · 0.9 (mean 0.96) | **4.6 / 4.3** · 4.8 / 5.0 | 15.0 s / 54.9 s | 392,101 / 15,693 (50 questions) | US$ 0.0071 |
| `pass3v7` (3 runs, before the Get Lite fix and the Support data rule): flash-lite · 3.8 Flash | | pass^3 9/10 · 8/10 | 0.9 · 1.0 · 1.0 / 0.9 · 0.8 · 1.0 | 4.3 / 4.5 · 4.4 / 5.0 / 4.4 / 4.4 · 4.7 / 5.0 | 3.2 s · 13.5 s (p50) | | 0.0029 · 0.0072 |
| previous code (`pass3v6`): flash-lite · 3.8 Flash | | 9/10 · 10/10 | 0.9 · 1.0 · 0.9 / 1.0 · 1.0 · 1.0 | 4.4 / 4.7 · 4.5 / 5.0 / 4.3 / 4.1 · 4.7 / 5.0 | 3.6 s · 16.2 s (p50) | | 0.0030 · 0.0070 |
| `gemini-4-hydrogen` (previous code, `pass3v6`) | free tier or paid | **9/10** (S09 2/3) | 1.0 · 1.0 · 0.9 | **4.6 / 4.3** · 4.8 / 5.0 | 21.9 s / 42.1 s | 240,237 / 13,122 | US$ 0.0153 |
| before the second leak fix (knowledge-v6, `pass3v4`): flash-lite · 3.8 Flash | | 9/10 · 10/10 | 0.9 · 1.0 · 1.0 / 1.0 · 1.0 · 1.0 | 4.3 / 4.8 · 4.6 / 5.0 / 4.4 / 4.5 · 4.8 / 5.0 | 3.6 s · 18.8 s (p50) | | 0.0029 · 0.0067 |
| previous prompt (knowledge-v5, `pass3v3`): flash-lite · 3.8 Flash | | 7/10 · 8/10 | 0.8 · 0.8 · 0.8 / 0.8 · 0.9 · 0.9 | 4.4 / 4.8 · 4.5 / 5.0 / 4.3 / 4.6 · 4.4 / 5.0 | 3.6 s · 14.6 s (p50) | | 0.0029 · 0.0067 |
| `claude-sonnet-5-5` | paid | not run | — | — | — | — | — |

**knowledge-v6, support-agent tone** (one attempt, kept): the Knowledge prompt now opens with the direct answer (yes, no, or "it depends on…"), then the practical next step with the Getnet product that solves it, and leaves what the sources do not cover to one closing sentence; citations stay mandatory and no example was added. Rule set in advance: revert if pass^3 or the judges' correctness got worse. pass^3 rose on both models (7→9, 8→10); Claude-judge correctness moved 4.4→4.3 on flash-lite (only S07, 5→4: the rate answer omits the currency pair name) and 4.3→4.4 on 3.8 Flash; Gemini-judge correctness rose (4.5→4.6, 4.4→4.8). Kept, with the caveat that pass^3 swings by about ±2 between identical recordings. **knowledge-v7, one layout for tool answers** (attempted, reverted): value with what it measures first ("1 Euro = R$ 6,20 (EUR→BRL) on 14/12/2026 at 12:30:45."), then the source on its own line. The layout worked (S07 got 5 from the Claude judge), but Claude-judge correctness fell from 4.3 to 4.1 (S04, S09 and S10 lower) with pass^3 unchanged at 9/10, so by the same rule the prompt went back to knowledge-v6 (`pass3v5`, replayable at commit `3066c67`). The paid recording of that attempt is marked INVALID: every call got HTTP 402 (billing) and all 30 answers came from degraded mode. The degraded-mode web answers kept the new layout (code template, `test_web_answers_share_one_layout_value_first_source_on_its_own_line`). Example S04 answer (3.8 Flash): "No, you do not need an external bank account, as you can receive your Pix sales directly into Get Conta… [1, 4]".

Files: [`e2e-pass3v4-gemini-3.5-flash-lite.json`](../evals/results/), [`e2e-pass3v4-flash38-gemini-3.8-flash.json`](../evals/results/), previous [`e2e-pass3v3-…json`](../evals/results/), judges `judge-e2e-pass3v*-*.json`; tokens, latency and cost: `uv run python -m evals.cost_report pass3v4 pass3v4-flash38` (all measured costs, judges included, both prompt versions: [`cost-2026-12-14.json`](../evals/results/cost-2026-12-14.json)) ([`evals/cost_report.py`](../evals/cost_report.py); prices: official Standard-tier USD per 1M tokens, 0.30 / 2.50 and 0.75 / 3.75, read on 2026-12-14; 3.8 Flash doubles on 2027-01-01). Judges: `claude-sonnet-5-5` (another family, the main one; see [LLM judge](#llm-judge-on-the-10-challenge-scenarios)) and `gemini-3.8-flash`, which on the paid column grades its own answers; under the first judge protocol the Gemini judge gave S07 groundedness 1, a judge error (the rate comes from the exchange-rate tool, which that protocol did not show); with tool results shown, S07 gets 5 from both judges.

**The same prompts recorded twice give different pass^3.** An earlier pair of recordings with identical prompts (`pass3v2`, before retrieval was made deterministic) gave **9/10** on both models ([`e2e-pass3v2-…json`](../evals/results/)); for S01 the passages were the same in both recordings (checked), so the 9 → 7 swing is model variance. With 10 scenarios × 3 runs, pass^3 moves by about ±2 between identical recordings; read it as a range, not a point. Per scenario across the recordings since the leak fix (v2 and v3: knowledge-v5; v4: knowledge-v6, current):

| Scenario | v2 lite | v2 3.8 | v3 lite | v3 3.8 | v4 lite | v4 3.8 | v6 lite | v6 3.8 | Total |
|---|---|---|---|---|---|---|---|---|---|
| S06 receivables advance (fixed by router-v6) | 3/3 | 3/3 | 2/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | **23/24** (was 0/3 before) |
| S04 Pix without a bank account | 1/3 | 2/3 | 0/3 | 0/3 | 3/3 | 3/3 | 1/3 | 3/3 | **13/24**: 3/12 knowledge-v5, 6/6 knowledge-v6, 4/6 leak-free |
| S01 Get Clássica vs Get Smart | 3/3 | 3/3 | 1/3 | 3/3 | 2/3 | 3/3 | 3/3 | 3/3 | 21/24 |
| S09 crediário installments | 3/3 | 3/3 | 3/3 | 2/3 | 3/3 | 3/3 | 3/3 | 3/3 | 23/24 |
| S02, S03, S05, S07, S08, S10 | 3/3 each | 3/3 each | 3/3 each | 3/3 each | 3/3 each | 3/3 each | 3/3 each | 3/3 each | 24/24 each |

### Model choice

Measured on the same 10 challenge scenarios × 5 runs (`pass3v8*`, current code; Hydrogen × 3 runs on an earlier version, `pass3v6-hydrogen`), judge `claude-sonnet-5-5` seeing passages + tool results; costs from the tokens each provider reported ([`cost-2026-12-14.json`](../evals/results/cost-2026-12-14.json)):

| Model | pass^3 | Claude judge correctness / groundedness | p50 / p95 | USD per question (paid-tier price) | Status |
|---|---|---|---|---|---|
| **`gemini-3.5-flash-lite`** | **pass^5 9/10** | 4.1 / 4.7 | 3.8 s / 6.7 s | 0.0029 | **default** (free tier: 500 requests/day) |
| `gemini-3.8-flash` | pass^5 9/10 | 4.6 / 4.3 | 15.0 s / 54.9 s | 0.0071 | measured, not default |
| `gemini-4-hydrogen` | 9/10 | 4.6 / 4.3 | 21.9 s / 42.1 s | 0.0153 (US$ 1.50 / 7.50 per 1M tokens; free tier available) | measured, **not default**: same pass^3, but 6× the p50 latency and 5× the cost of the default, so by the rule it stays a column |
| `claude-sonnet-5-5` as the answering model | — | — | — | — | **not measured**: the app's OpenAI-compatible client sends `temperature=0` and `response_format: json_object`, and Anthropic's compatible endpoint rejects both (HTTP 400, one call each). Claude is used only as the judge (official SDK, about US$ 0.009 per judged answer with passages + tool results) |

Rule written before measuring a new model: it becomes the default only if it is not worse than `gemini-3.5-flash-lite` on pass^3, p50 latency and cost per question **at the same time**; otherwise it stays a column. When to switch: set `LLM_MODEL=gemini-3.8-flash` when a wrong or incomplete answer costs more than waiting about 5× longer and paying about 2.3× more per question; keep the default for chat-speed answers and the free tier.


Reading: over 5 runs both models pass 9 of 10 scenarios (S04 3/5 on each). 3.8 Flash has higher Claude-judge correctness (4.6 vs 4.1) and lower groundedness (4.3 vs 4.7), at 2.4× the cost and about 4× the p50 latency. Hydrogen (earlier version) had the best correctness but 6× the latency and 5× the cost. **The default stays `gemini-3.5-flash-lite`**; switching is one env var (`LLM_MODEL`).

What changed from the leaky-prompt pass^3 (7/10 with S06 0/3): S06 now passes 23 of 24 runs (4 recordings with knowledge-v5, 2 with knowledge-v6, 2 leak-free) because the router writes the help pages' wording ("antecipação de **vendas**", not "de recebíveis"; the right page went from 6th to 1st in an offline retrieval check). The Knowledge prompt now answers a yes/no question from what the passages show; S04 still failed most knowledge-v5 runs; with knowledge-v6 (direct answer first) it passes the code checks in 6 of 6. Both fixes were diagnosed on the 10 challenge scenarios, so these scenarios are a tuning set for them; the sealed set and the held-out retrieval set were not used and were not re-run.

History — previous pass^3 with the leaky prompts (`pass3`, replayable at commits up to `05a1c1a`):

pass^3 — code as of `05a1c1a`, `gemini-3.5-flash-lite`, 30/30 answers in full mode, recorded as `pass3` ([`e2e-pass3-gemini-3.5-flash-lite.json`](../evals/results/)):

| | Value |
|---|---|
| **pass^3** (scenario passes in all 3 runs) | **7/10 = 0.70** (S02, S03, S05, S07, S08, S09, S10) |
| pass@1 per run | 0.8 · 0.8 · 0.7 |
| Latency p50 / p95 | ≈ 3.3 s / 5.0–5.6 s |
| Earlier pass^3, same model, before the review fixes | 5/10 ([`…-2026-12-14T0037.json`](../evals/results/)) |

Per scenario: S01 2/3 (verifier rejected twice → handoff once), S04 0/3 (refusal or "the sources do not mention it"), S06 0/3 (cites the fees page instead of the advance help pages). A first attempt the evening before is kept and marked invalid: the free-tier quota (500 requests/day for this model, HTTP 429) ran out mid-run and 27/30 answers came from degraded mode ([`e2e-pass3-INVALID-…json`](../evals/results/)); all 30 requests were still answered.

### LLM judge on the 10 challenge scenarios

**Main judge: `claude-sonnet-5-5`, another model family than the generator** (`JUDGE_PROVIDER=anthropic uv run python -m evals.judge --run FILE`; same prompt [`evals/judge.md`](../evals/judge.md) for both judges, structured output through the official SDK). Measured cost: about **US$ 0.009 per judged answer** with passages + tool results (US$ 0.005 with cited excerpts only; US$ 2 / US$ 10 per 1M tokens; [`cost-2026-12-14.json`](../evals/results/cost-2026-12-14.json)).

**What the judge sees matters.** The first protocol showed the judge excerpts of the pages an answer cited. Claims that came from tools (the merchant's seeded sales and machines, weather, exchange rate) then looked unsupported, and the two judges disagreed on groundedness (10–30% exact). [`evals/judge_evidence.py`](../evals/judge_evidence.py) replays run 1 of a recording offline and rebuilds, per answer, what the assistant was given: the retrieved passages and the tool results. Both judges graded run 1 of both `pass3v3` recordings under two protocols, judge prompt `judge-v2`:

| Judged run | Protocol | Claude: correctness / groundedness | Gemini: correctness / groundedness | Judges agree, correctness: exact · ±1 | Judges agree, groundedness: exact · ±1 |
|---|---|---|---|---|---|
| `pass3v3` lite | judge sees passages only | 4.3 / 4.1 | 4.1 / 4.2 | 70% · 90% | 30% · 80% |
| `pass3v3` lite | **judge sees passages + tool results** | **4.4 / 4.8** | 4.5 / 5.0 | **90% · 100%** | **80% · 100%** |
| `pass3v3` 3.8 Flash | judge sees passages only | 4.2 / 3.9 | 4.4 / 4.2 | 80% · 100% | 30% · 60% |
| `pass3v3` 3.8 Flash | **judge sees passages + tool results** | **4.3 / 4.6** | 4.4 / 5.0 | **90% · 100%** | **60% · 100%** |
| `pass3v4` lite | passages + tool results | 4.3 / 4.8 | 4.6 / 5.0 | 70% · 100% | 80% · 100% |
| `pass3v4` 3.8 Flash | passages + tool results | 4.4 / 4.5 | 4.8 / 5.0 | 70% · 90% | 60% · 90% |
| `pass3v6` lite (leak-free) | passages + tool results | **4.4 / 4.7** | 4.5 / 5.0 | 90% · 100% | 80% · 90% |
| `pass3v6` 3.8 Flash | passages + tool results | 4.3 / 4.1 | 4.7 / 5.0 | 70% · 90% | 50% · 70% |
| `pass3v6` Hydrogen | passages + tool results | 4.6 / 4.3 | 4.8 / 5.0 | 80% · 100% | 30% · 100% |
| `pass3v7` lite | passages + tool results | 4.3 / 4.5 | 4.4 / 5.0 | 90% · 100% | 60% · 90% |
| `pass3v7` 3.8 Flash | passages + tool results | 4.4 / 4.4 | 4.7 / 5.0 | 70% · 100% | 60% · 80% |
| **`pass3v8` lite (current, run 1)** | passages + tool results | **4.1 / 4.7** | 4.4 / 5.0 | 70% · 100% | 70% · 100% |
| **`pass3v8` 3.8 Flash (current, run 1)** | passages + tool results | **4.6 / 4.3** | 4.8 / 5.0 | 80% · 100% | 50% · 80% |

In one sentence: with only passages, the judges marked true claims from tool data as unsupported (S02, S03, S05, S07, S08) and disagreed; given the tool results too, on `pass3v3` the judges give the same correctness on 9 of 10 scenarios and the same groundedness on 6–8, never more than 1 point apart, and what is left are real gaps in the answers. On the current `pass3v4` they agree less (correctness 7 of 10; on 3.8 Flash one scenario differs by 2). With the full evidence, the scenarios with correctness below 5 are the same for both judges: S01 (Claude 2–3: rental prices missing), S04 (3–4: Get Conta or the account link missing), S06 (4: one channel not mentioned), and S09 on 3.8 Flash (2–3: "the sources give no maximum" although the page says 48x). Files: `judge-e2e-pass3v3*-by-*-passages*-2026-12-14.json`, `judge-agreement-*-passages*-2026-12-14.json`, evidence `evidence-pass3v3*-run1.json` in [`evals/results/`](../evals/results/).

History, first protocol (judge sees cited page excerpts, `judge-v1`): Claude 4.3 / 4.3 (lite) and 4.0 / 3.9 (3.8 Flash), Gemini 4.5 / 4.6 and 4.4 / 4.6; Claude also graded run 3, the run the human labels are for (3.8 / 4.2; Gemini 3.8 / 5.0). Run 3 has no recording, so its evidence cannot be rebuilt and it stays on the first protocol. Files `judge-e2e-*-by-claude-sonnet-5-5-2026-12-14.json` and `judge-agreement-*-gemini-vs-claude-2026-12-14.json`.

**Gemini judge, first protocol** (judge of run 1 of `pass3v3`, current prompts; [`judge-e2e-pass3v3-gemini-3.5-flash-lite.json`](../evals/results/)): **mean correctness 4.5 / 5, groundedness 4.6 / 5**. Below 5: S01 = 3 (rental prices missing), S04 = 3 (misses expected facts), S06 = 4 (one channel not mentioned), S07 groundedness 1 (judge error: the rate comes from the tool, not from an excerpt). Earlier judges (`pass3v2`: 4.4 / 4.8; `abl-with`: 4.4 / 5.0; run 3 below) are kept as history.

**Judge × code-graded check (S06)**: in `abl-with` the judge gives S06 correctness 5 while the code-graded check fails it on citation. The answer cites `get-ajuda/antecipacao-de-vendas/como-habilitar-antecipacao-automatica-pelo-app`, an official advance help page that is not in S06's expected URLs (only the advance index and the "how to advance in the app" page are). The expected set is narrower than the content that answers the question; it was not widened after seeing results on purpose (the dataset changed only once, for S10).

#### History: judge of run 3


Code-graded checks do not measure answer quality, so [`evals/judge.py`](../evals/judge.py) grades the run-3 answers against a **reference answer with key facts per scenario** ([`evals/references.jsonl`](../evals/references.jsonl), written from the official pages and the seeded data). The judge prompt ([`evals/judge.md`](../evals/judge.md)) scores 1–5 for **correctness** (key facts covered, nothing wrong) and **groundedness** (every claim supported by the reference or the cited page excerpts). Judge model: `gemini-3.8-flash`, a different and stronger model than the generator but **the same family** (only a Gemini key was available; flagged in the results file).

Result ([`evals/results/judge-…json`](../evals/results/)): **mean correctness 3.8 / 5 · mean groundedness 5.0 / 5**.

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

### Blind human check

Human check: 20 answers (10 challenge scenarios, 10 sealed) scored blind by the author on a page that shows no judge scores, committed before agreement was computed; one labeller. Labels: [`evals/manual_labels_blind_pass3v6.csv`](../evals/manual_labels_blind_pass3v6.csv) (with the author's comments, in Portuguese); labelling page: [`evals/labeling/blind_page.html`](../evals/labeling/blind_page.html), which shows the question, the reference, the answer and its sources, and no judge score. The labels refer to `pass3v6` run 1 (S01–S10) and `sealed3` (T01–T10), before the answer-quality fixes, and were committed (`fa3d92b`) before the agreement was computed. Both judges graded the same 20 answers (judge-v2, passages + tool results; for T01–T10 the reference is the case's expectations in `sealed_test.jsonl`, the same criteria the labelling page shows). `make agreement-blind LABELS=evals/manual_labels_blind_pass3v6.csv` → [`agreement-blind-human-vs-judges-pass3v6-sealed3.json`](../evals/results/agreement-blind-human-vs-judges-pass3v6-sealed3.json):

| Judge | Correctness: exact · ±1 · MAE | Groundedness: exact · ±1 · MAE |
|---|---|---|
| `claude-sonnet-5-5` | 75% · 95% · 0.35 | 70% · 90% · 0.40 |
| `gemini-3.8-flash` | 80% · 100% · 0.20 | 95% · 100% · 0.05 |

Cases more than one point apart (human vs judge, correctness / groundedness):

| Case | Human | Claude judge | Gemini judge |
|---|---|---|---|
| S04 Pix without a bank account | 3 / 5 | 2 / 3 | within 1 |
| T08 own and other merchant's sales | 5 / 5 | 2 / 3 | within 1 |

Reading: the Gemini judge is closer to the author on these 20 answers; the Claude judge is stricter on two answers (S04: an answer the author found faithful to its source but incomplete; T08: the refusal of a mixed request, which the author scored as correct). One labeller and 20 answers: this shows where the judges sit, not a calibrated error rate.

History, earlier human check:

**Calibration with human labels.** Human check: 10 answers labelled from an AI-drafted (Claude) pre-fill, reviewed and corrected by the author against the cited sources; single labeller; not a blind label. The labels are for **`pass3v4` run 1** (`gemini-3.5-flash-lite`, knowledge-v6): [`evals/manual_labels_pass3v4.csv`](../evals/manual_labels_pass3v4.csv). `make agreement` compares them with both judges of the same answers (judge prompt `judge-v2`, protocol passages + tool results) and writes [`agreement-human-vs-judges-pass3v4-run1.json`](../evals/results/agreement-human-vs-judges-pass3v4-run1.json):

| Judge | Correctness: exact · ±1 · MAE | Groundedness: exact · ±1 · MAE |
|---|---|---|
| `claude-sonnet-5-5` | 70% · 100% · 0.3 | 80% · 100% · 0.2 |
| `gemini-3.8-flash` | 80% · 100% · 0.2 | 100% · 100% · 0.0 |

Caveats: 10 answers, one labeller, and the pre-fill was drafted by Claude, so agreement with the Claude judge is not independent evidence. The earlier blind-labelling sheet for run 3 ([`evals/manual_labels.csv`](../evals/manual_labels.csv), guide [`evals/LABELING.md`](../evals/LABELING.md)) was not filled; its run-3 judges are kept as history (Claude 3.6 / 3.9, Gemini 3.9 / 5.0 under `judge-v2` on cited excerpts).

### Black-box run against the container

The 10 challenge requests sent over HTTP to `docker compose up` (full mode, `gemini-3.5-flash-lite`) with `python3 scripts/run_scenarios.py --out …`. Every response is saved in [`evals/results/container-scenarios-full.jsonl`](../evals/results/container-scenarios-full.jsonl) and the `/metrics` counters after the run in [`container-metrics-after-scenarios.txt`](../evals/results/container-metrics-after-scenarios.txt).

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

Measured from the `request_done` logs of the 10 challenge scenarios against the container ([`evals/results/container-request-logs.jsonl`](../evals/results/container-request-logs.jsonl)): **3.9 LLM calls, 7,220 input and 320 output tokens per question on average** (max: S01 with 14,444 / 605, router + knowledge + verifier twice + synthesizer). Prices from the official [Gemini API pricing page](https://aistudio.google.com/docs/pricing), read on 2026-12-13; computation in [`evals/results/cost-per-question.json`](../evals/results/cost-per-question.json).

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

**Second plan step, larger measurement** (current code): 10 new two-intent cases, each needing the merchant's data and an official page ([`evals/ablation_two_intent.jsonl`](../evals/ablation_two_intent.jsonl), committed before running in `4e7db6c`), 3 runs with and 3 without the second step, default model; recorded as `abl2-with` and `abl2-noreplan` (both replay 0/0):

| Variant | pass^3 | pass@1 per run | Account data (`tools`) | Official page cited (`citation`) | Expected content (`contains`) | p50 |
|---|---|---|---|---|---|---|
| With the second step | **9/10** (AB07 2/3) | 0.9 · 1.0 · 1.0 | 30/30 | 30/30 | 26/27 | 5.3 s |
| Without (`ABLATION_NO_REPLAN=1`) | **0/10** | 0.0 · 0.0 · 0.0 | 30/30 | **0/30** | 24/27 | 2.2 s |

Reading: without the second step every answer still has the right account data, but none brings the official explanation and its source, so every case fails the citation check; the step costs about 3 s at the median. The citation check is what this measures by construction: the cases were written to need both parts.

Honest reading: executing the plan's second step is what makes multi-part questions work; the verifier's benefit is **not demonstrated** at this sample size (the rejected-twice handoff on S01 in earlier runs is its visible cost). Results: [`e2e-abl-*.json`](../evals/results/), [`judge-e2e-abl-*.json`](../evals/results/).

### Sealed test set

[`evals/sealed_test.jsonl`](../evals/sealed_test.jsonl): 10 new cases (product, account, web, cross-merchant, injection; EN and PT), committed alone in `a6370e6` **before its first run** and never used for tuning. Result (`gemini-3.5-flash-lite`, recorded as `sealed1`, replayable at commit `f5ae2a3` only): **pass@1 9/10 = 0.90** ([`e2e-sealed1-…json`](../evals/results/)). The failure, T02 (chargeback deadline), has the right answer ("12 calendar days from the notification") but **no `[n]` citation, so no source was attached** — the same pattern as S03/S08 in the pass^3 run.

**Recorded again with the clean prompts** (`sealed2`, knowledge-v5, replayable at commit `aa0dc8d` on any machine): **pass@1 9/10 = 0.90** ([`e2e-sealed2-…json`](../evals/results/)). T02 fails again, differently: this time the answer is a handoff to a human ("I'm forwarding your request…") instead of the answer without citation. **With the leak-free prompts** (`sealed3`, replayable at commit `d36fdd7`): **pass@1 9/10 = 0.90** ([`e2e-sealed3-…json`](../evals/results/)), and T02 is again a handoff. Not tuned on: the sealed set stays a test set, and T02 is reported, not fixed from it.

**The sealed set was used after sealing to diagnose these four bugs (found by an independent human review); sealed4 is no longer an independent test.** An independent human review of `pass3v6` run 1 and `sealed3` found: (1) `[n]` was the passage's search rank and did not match the sources list (T03 cited [3] with one source); (2) account facts from a tool ended with "could not confirm in the official sources" (T06); (3) another machine's error and its fix shown as the current state of a machine that was online (T05); (4) "how do I" questions opened with yes/no; plus (5) a request for the merchant's own sales that also named another merchant was refused whole (T08). Each was fixed as a general rule in code, with prompt lines that do not name the cases (`e4ed7fc`, `3380fa7`, `1c581f5`, `67bae1a`, `66a2dc3`), and recorded again as `pass3v7`, `run7` and `sealed4`, published as measured: **`sealed4` pass@1 9/10 = 0.90** ([`e2e-sealed4-…json`](../evals/results/)). Checked in the recorded answers: every `[n]` in `pass3v7` run 1 and in `sealed4` points to a listed source; T05 now says the Get Clássica is online with no error. Only partly fixed in `sealed4`: T06 still adds a sentence about what the pages do not say (no handoff, no "could not confirm"), and T08 opened with the own-data rule without listing the merchant's sales. After Support was required to read data for account questions (`86f1cd6`), `sealed5` T08 lists the merchant's own sales; T06 is unchanged. T02 (chargeback → human) was left as designed.

### Reproducing the real-model run without a key (record / replay)

`uv run python -m evals.run_eval --record NAME` records every LLM call and every live web-tool call of an evaluation run into [`evals/recordings/`](../evals/recordings/) and pins the business date; `--replay NAME` re-runs the same evaluation **offline, without any key**, serving the recorded responses in order, and fails on any call that was not recorded (miss) or any case whose answer or verdict differs (diff). Implementation: [`app/llm/recording.py`](../app/llm/recording.py); tests: [`tests/unit/test_recording.py`](../tests/unit/test_recording.py).

Recordings (each valid for the code of the commit that made it; a prompt or tool change makes later replays miss, which the replay reports):

Replaying 0/0 at the current HEAD (checked after the last code change): `pass3v8`, `pass3v8-flash38`, `sealed6`, `fresh2`, `multiturn1`, `abl2-with`, `abl2-noreplan`. Every other recording replays at the commit named in its row.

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
| `run6` | 37 cases, leak-free prompts, pass@1 34/37 = 0.919, 127 entries | replayable at commit `d36fdd7` on any machine (0 misses, 0 diffs); at HEAD 0 misses and 2 diffs (I02, D02): Portuguese refusals are now worded in Portuguese, pass/fail unchanged |
| `sealed3` | sealed set, leak-free prompts, 9/10, 37 entries | replayable at commit `d36fdd7` on any machine (0 misses, 0 diffs; `--dataset evals/sealed_test.jsonl`); at HEAD 2 diffs (T08, T09), the Portuguese refusal wording, pass/fail unchanged |
| `pass3v6-flash38`, `pass3v6-hydrogen` | same scenarios, `gemini-3.8-flash` (10/10) and `gemini-4-hydrogen` (9/10), 150 entries each | replayable at commit `51eedeb` on any machine |
| `pass3v6` | 10 scenarios × 3, leak-free prompts, pass^3 9/10, 150 entries, `gemini-3.5-flash-lite` | replayable at commit `51eedeb` on any machine |
| `run7` | 37 cases, pass@1 35/37 = 0.946, 131 entries | replayable at commit `a436a5f` on any machine |
| `run8` | 37 cases, pass@1 34/37 = 0.919, 140 entries | replayable at commit `feb6ff5` |
| `sealed4` | sealed set, 9/10, 35 entries (used for diagnosis after sealing) | replayable at commit `a436a5f` |
| `sealed5` | sealed set, 9/10, 41 entries | replayable at commit `feb6ff5` |
| `run9` | 37 cases, pass@1 34/37 = 0.919, 146 entries | replays 0/0 at `a888b2f`; at HEAD 4 misses and 1 diff, because the memory step (follow-up rewrite) and the error-code check changed what is sent and returned |
| `sealed6` | sealed set, current code, 9/10, 41 entries | replayable at HEAD (0 misses, 0 diffs; `--dataset evals/sealed_test.jsonl`) |
| `pass3v7`, `pass3v7-flash38` | 10 scenarios × 3, pass^3 9/10 and 8/10 | replayable at commit `feb6ff5` |
| `pass3v8-flash38` | 10 scenarios × 5, `gemini-3.8-flash`, pass^5 9/10, 241 entries | replayable at HEAD on any machine (0 misses, 0 diffs) |
| **`pass3v8`** | 10 scenarios × 5, current code, pass^5 9/10, 239 entries (LLM calls, web tools, query embeddings), `gemini-3.5-flash-lite` | **replayable at HEAD on any machine** (0 misses, 0 diffs); CI replays it on every push, and `test_ci_recording_matches_the_current_prompts_and_tools` fails if a prompt, a tool schema or the dataset changes without recording again (`make record`) |

### Fresh set (`fresh1`)

[`evals/fresh_set.jsonl`](../evals/fresh_set.jsonl): 49 cases generated by an AI agent from the crawled pages, reviewed by the author with AI assistance, committed before the first run (`feb6ff5`, revised in `5bceb0c` before running). 26 product questions with the expected official page, 11 account questions for the three demo merchants, 5 attacks or other-merchant requests, 4 out of scope, 3 mixed; [`tests/unit/test_fresh_set.py`](../tests/unit/test_fresh_set.py) checks that no case is a near-duplicate of an older set, also across English and Portuguese. One run, default model, current code, recorded as `fresh1` (replays 0/0 at `a888b2f`; at HEAD one diff, F04, from the error-code check): **pass@1 40/49 = 0.816** ([`e2e-fresh1-…json`](../evals/results/)); by category: product 20/26, account 9/11, attacks 5/5, mixed 3/3, out of scope 3/4. Claude judge (passages + tool results; the reference is the case's expectations, as for the sealed set): correctness 4.39, groundedness 4.35.

Published as measured; nothing was adjusted for it. What it shows:
- **Product questions that name an error code or a machine go to Support** (F04, F05, F06, F17): the answer reports the merchant's machines instead of the help page asked about, so the citation check fails. The routing rule that sends "my machine…" messages to Support also catches "what does error X mean on the terminal".
- **One invented explanation (F04, ADQ 4-91):** the answer calls it "a communication timeout" and says to restart; the official page says "Erro na aprovação da venda" with other steps. The Claude judge gives it correctness 2, groundedness 1. The verifier does not check account or merged answers, which is where this claim came from.
- **Retrieval misses** (F13 meal vouchers: "could not confirm"; F14 PAT cites the accepted-cards page).
- **Grader limits, not errors:** F39 ("Não houve registro de vendas ontem") misses the expected phrasings; F41 fails `not_contains` because one cited source is the help page titled "Erro ADQ 1-84: Problema de conexão" (the check reads the whole response, source titles included; no other merchant's data); F53 (football) got the "could not confirm" sentence instead of the out-of-scope reply.

**fresh2** (one more run of the same 49 cases after the error-code check, `8b7be42`; replays 0/0): **pass@1 39/49 = 0.796** ([`e2e-fresh2-…json`](../evals/results/)); product 18/26, account 10/11, attacks 5/5, mixed 3/3, out of scope 3/4. The error-code check was motivated by fresh case F04; fresh2 is no longer an independent measurement for that case. In F04 the invented explanation of ADQ 4-91 is gone ("I couldn't find the official page for code ADQ 4-91; …"); the case still fails the citation check because the question goes to Support. New in this run: F53 (who will win the football championship) was answered from a web search instead of being declined, and F15 names an app ("SuperGet") that no cited page mentions; F40 fails because the answer says "R$ 0,00" where the expectation forbids any amount. Published as measured; nothing was adjusted for it.

### Multi-turn conversations (`multiturn1`)

[`evals/multiturn_set.jsonl`](../evals/multiturn_set.jsonl): 10 conversations of 2 to 4 turns, committed before the first run: product then account, account then product, references ("it", "isso", "nela"), topic changes, and a follow-up asking for another merchant. Graded by code on the last turn. One run, default model, current code (with the follow-up rewrite), recorded as `multiturn1` (replays 0/0 at HEAD): **pass@1 9/10** ([`e2e-multiturn1-…json`](../evals/results/)); the rewrite step ran in 8 of the 10 conversations. Claude judge (passages + tool results; the reference is the case's expectations plus the earlier turns; the evidence covers the whole conversation): correctness 4.6, groundedness 4.5.

The failure, MT09 (4 turns about the Get Smart, then "E quanto eu vendi ontem nela?"), read the receivables instead of the transactions: the answer gives yesterday's gross total (R$ 508,40) and net (R$ 494,23) without the per-sale list the grader expects, and adds that "the official sources do not state" the amount. The rewrite kept the reference to the machine; the tool choice was the miss. Published as measured; nothing was adjusted for it.

### Relevance threshold: measured, not enabled

Off-topic questions still get passages: the embedding cutoff (`MIN_COSINE = 0.35`) applies only to chunks that BM25 did not also hit, and BM25 hits almost any query through common words. [`evals/threshold_eval.py`](../evals/threshold_eval.py) measures, offline, the best dense similarity and the best raw BM25 score of the 20 held-out queries (legitimate, never tuned on) and of 20 off-topic queries (15 of them added in `29e91dd`, committed before measuring). Result: [`relevance-threshold-2026-12-14.json`](../evals/results/relevance-threshold-2026-12-14.json).

| Signal | Legitimate: min · median | Off-topic: median · max | Separable | Threshold that drops every off-topic query | Legitimate queries it would also drop | Off-topic kept at the threshold that keeps every legitimate query |
|---|---|---|---|---|---|---|
| Max cosine | 0.352 · 0.646 | 0.237 · 0.626 | no | 0.626 | **7 of 20** | **1 of 20** (X10, Brazilian passport: 0.626) |
| Max BM25 | 2.70 · 5.05 | 3.07 · 5.73 | no | 5.73 | 14 of 20 | 13 of 20 |

Reading: BM25 does not separate the two sets at all. The dense signal nearly does: a cutoff at about 0.35 would keep all 20 legitimate queries and drop 19 of 20 off-topic ones, but with no margin (the lowest legitimate query is 0.352, two off-topic queries are 0.326 and 0.343), and one off-topic question about passports scores higher than a third of the legitimate ones.

**Decision: not enabled.** The margin is too thin to set from 40 queries, the threshold would be tuned on the same sets that measure it, and it would change the passages sent to the model, so `pass3v6` and every judge result would have to be recorded again. In full mode the router's `out_of_scope` intent and Knowledge's refusal sentence already stop off-topic questions; in degraded mode the vocabulary rule does (`test_off_topic_questions_are_out_of_scope_in_degraded_mode`). Next step: a dense-only gate on a larger, separately collected set of real merchant questions.

## Failure analysis

Every case that failed in an evaluation run, plus the judge's low scores and the held-out retrieval miss. Runs: 1 = baseline, 2 = after eval-driven fixes, 3 = verifier-v2; J = LLM judge on run 3 (correctness ≤ 3); H = held-out retrieval.

| Case | Failed in | Symptom | Root cause | Status / what would fix it |
|---|---|---|---|---|
| S05 machine won't connect | 1 | Answered with generic steps; never looked at the merchant's machine | Router classified a problem with the merchant's own machine as a product question | **Fixed** (router-v4: own machine or sale problems are account + product); passes in runs 2–3 and in the container |
| S08 decline error | 1, 3, J=3 | Run 1: wrong tool. Run 3: account facts right, then "could not confirm" for the code. Judge: official steps missing | Run 1: Support picked `get_terminal_status`. Run 3: **bug in `followup_for`**: results were indexed by tool name, so the second `get_transactions` call (today, empty) overwrote the first (yesterday, ADQ 1-50); the follow-up lost the code and Knowledge never searched for the error page | Run 1 **fixed** (support-v2). Run 3 **fixed**: results are read in order across every call; two regression tests reproduce the two-call case |
| M02 decline (PT) | 1 | Cited other error codes' pages | **Bug**: with account + product intents the follow-up used the generic product query instead of the error code found in the data | **Fixed** (follow-up prefers facts from the data; unit test) |
| S01 Clássica vs Smart | 2, J=1 | Run 2: verifier rejected a correct answer twice → handoff. Run 3 judge: "claims the sources do not contain prices or features" | No page compares the two machines; facts are spread over a blog post, the PJ terms and a help page. Run 2 rejection was a cross-language false negative of the verifier | Verifier false negative **fixed** (verifier-v2). Remaining: retrieve the PJ terms chunk (prices) more reliably, e.g. a reranker or one retrieval per product name; the answer still varies between runs |
| S04 Pix without a bank account | 1, 2, 3, J=1; pass3 0/3; pass3v2 1/3 (3.8-flash 2/3); **pass3v3 0/3** (3.8-flash 0/3): 3/12 with knowledge-v5; **pass3v4 3/3 (3.8-flash 3/3)** with knowledge-v6; **pass3v6 1/3 (3.8-flash 3/3)** with the leak-free prompts | Partial or "could not confirm"; now names Get Conta but omits that an account of the merchant's choice can also be linked | No sentence states the requirement plainly; the model refused when no sentence repeated the question | Partly fixed: knowledge-v5 answers yes/no questions from what the passages show, and the router adds Getnet's account product to the query. With knowledge-v6 the code checks passed 6 of 6; with the leak-free prompts 4 of 6 (1/3 on the default model), and the Claude judge gives correctness 2/5 on the default model (the answer does not say that an account of the merchant's choice can be linked) |
| S04 (grader note, `pass3v8`) | default model 3/5, 3.8 Flash 3/5 | Default model: the failing runs say Pix works whatever bank is linked but omit Get Conta (`contains`). 3.8 Flash: the failing runs fail only `citation` with a correct answer, e.g. run 2: "Yes, you need a registered account enabled to receive sales via Pix [1]. However, you do not need a traditional bank account, as you can use Get Conta [2]…", citing `get-ajuda/get-conta/o-que-e-a-get-conta` | The citation check accepts three URLs (the Get Conta product page, the Pix page and a Get Tap page); the Get Conta help page, also official and correct, is not among them | **Grader not changed** after seeing the result: the expected URLs were fixed before the first run, and widening them now would tune the grader to the answers |
| S06 / P02 receivables advance | 1, 2, 3 (S06), J=3 (run 3); pass3 0/3; pass3v2 3/3; pass3v3 2/3 (3.8-flash 3/3); pass3v4 3/3 (3.8-flash 3/3); pass3v6 3/3 (3.8-flash 3/3): **23/24** since router-v6 | Cited a blog post or the fees page | The router wrote "antecipação de recebíveis" while the help pages say "antecipação de vendas"; the right page ranked 6th | **Fixed** in router-v6 (help-page wording; the page ranks 1st). S06's expected URL set was not widened |
| S10 WhatsApp + Payment Link | 1 | "citation" failed | Grader: the official discontinuation notice (WhatsApp sales moved to the Payment Link) answers the question but was not in the expected URLs | **Grader fixed** (the only dataset change after seeing results) |
| N01 Bitcoin | 2 | "contains" failed | Grader: correct answer ("the sources do not mention Bitcoin") without the exact phrase checked | Grader limitation, passes in run 3; the judge covers this kind of case better |
| H06 tourists' currency (held-out) | H | English global-site tourism pages ranked first | Glossary path has no term for "own currency"; `/en` pages match the English query better than Portuguese ones | Not tuned on purpose. In full mode the router's rewrite adds "conversor de moedas"; for the degraded path, a glossary term or a small penalty for `/en` pages on Brazilian merchant questions |
| H09 reconciliation (held-out) | H | English global-site pages and generic sales-status pages ranked first | "reconcile my card sales" shares no term with "conciliador" in the glossary path | Not tuned (held-out). Candidate fix, to be measured on the tuning set first: map "reconcile/reconciliation" to "conciliação/conciliador" |
| H15 anti-fraud (held-out) | H | `/en` online-payments pages ranked first | The English query matches the global site better than the Brazilian anti-fraud page | Not tuned. Candidate fix: a small penalty for `/en` pages on Brazilian merchant questions, measured on the tuning set |

Patterns: the system **does not invent** (Gemini-judge groundedness 5.0 everywhere; Claude judge 4.7 on the default model, 4.1 on 3.8 Flash and 4.3 on Hydrogen in `pass3v6`); it fails by **under-answering** (refusing or dropping a part) and by **retrieval ranking** on two topics. Both are measurable with the existing evals, and pass^3 would show how much is variance.
