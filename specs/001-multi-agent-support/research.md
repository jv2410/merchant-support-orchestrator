# Research notes 001

Findings made while building, with the evidence. They feed decisions in `plan.md`.

## 2026-12-13 · Crawl and extraction (T05)

- The Brazilian content lives at `www.getnet.net/br/`; legacy `site.getnet.com.br` URLs redirect there (e.g. `/todas-as-maquininhas/` → `/br/nossas-solucoes/pagamentos-presenciais/maquininhas-pessoa-juridica`). `getnet.net/en` is the global corporate site and has no Brazilian product pages.
- trafilatura dropped the `<h1>` of help pages, and on error pages the H1 is the only place the code appears ("Erro ADQ 1-84: Problema de conexão"). It also reordered blocks. Replaced by a small parser of `<main>` blocks in document order (title from `<h1>`), with trafilatura as fallback for pages without `<main>`.
- De-duplicating repeated text removed legitimate repeated steps in instructions; de-duplication now applies to headings and paragraphs only, not list items.
- Result: 231 pages (181 pt-BR, 50 en), 839k characters, 748 chunks; all 22 error-code pages, crediário "Em até 48x*", Get Clássica R$ 79,90/mês and Get Smart R$ 129,90/mês, antecipação minimum R$ 50.

## 2026-12-13 · First retrieval probe (before T06)

Top-3 for four challenge questions:

| Question (EN) | BM25 on Portuguese rewrite | MiniLM embeddings on the English question |
|---|---|---|
| installments with crediário | crediário ×3 ✓ | split, crediário, chargeback (partial) |
| how receivables advance works | blog on antecipação, help antecipação ✓ | checkout blog, Getnet Connects ✗ |
| machine won't connect to the internet | Wi-Fi help, configurações ✓ | Get Conta, cards accepted, Get Tap ✗ |
| sell through WhatsApp with Payment Link | Payment Link blog, WhatsApp help ✓ | same ✓ |

Takeaways: the router's `search_query_pt` is necessary, not optional. MiniLM is weak across EN→PT for domain terms, so T06 compares `multilingual-e5-small` and embeds both the original and the Portuguese query, choosing by recall@5 on the eval set.

## 2026-12-13 · Retrieval tuning (T06)

Measured with `python -m evals.retrieval_eval` on the 15 eval cases with expected URLs, glossary query (degraded path, no LLM):

| Step | recall@5 | MRR |
|---|---|---|
| BM25 (glossary PT) + MiniLM (EN+PT) + RRF, help ×1.2 | 0.80 | 0.478 |
| + `retrieval_query` for flows where Knowledge runs after Support/memory, max 2 chunks per URL | 1.00 | 0.617 |
| + exact error-code boost (title match) | 1.00 | 0.717 |
| help ×1.2 replaced by blog ×0.8 (product pages are official too) | 1.00 | 0.758 |

- `multilingual-e5-small` is not available in fastembed 0.9.1 (only MiniLM 0.22 GB, mpnet 1 GB, e5-large 2.24 GB). Kept MiniLM: recall is already 1.0 with hybrid search and embedding both EN and PT queries; mpnet would quadruple the image size for MRR only.
- A long chargeback FAQ matched generic terms in many queries; capped at 2 chunks per URL instead of removing a legitimate page.

## 2026-12-13 · First real runs with Gemini (T10)

- **Gemini tool loop failed with HTTP 400 on the second call.** Gemini (thinking models) attaches a `thought_signature` to each tool call and requires it back. Rebuilding the assistant message dropped it. Fix: keep the provider's own assistant message (`LLMResponse.assistant_message`) and echo it verbatim. 4xx errors are no longer retried.
- **English question answered in Portuguese** (tool results and dates are Portuguese). Fix: the router returns `language`; every agent gets an explicit "Reply in English" / "Responda em português" line.
- **Scenario 1 (Get Clássica vs Get Smart) answered "could not confirm".** No page compares the two machines; the facts are spread over a blog post (Smart features), the PJ page terms (rental conditions) and a help page. Fixes: chunks under 250 characters (menus listing machine names) weighted ×0.5; Knowledge takes 6 passages; router adds the aspects to compare to `search_query_pt`; knowledge prompt v2 lists what sources say about each item in comparisons.
- **Grouped citations `[2, 5]` were not parsed**, so cited pages were missing from `sources`. Fixed with a test.
- Model choice for the default: `gemini-3.5-flash-lite` answered scenario 1 well in ~4 s; `gemini-3.8-flash` gave a similar answer in ~43 s. Default stays flash-lite.
- Retrieval eval after the short-chunk factor: recall@5 1.00, MRR 0.791.

## 2026-12-13 · Human handoff design (T17)

The plan proposed LangGraph `interrupt()` with a SQLite checkpointer. The independent spec reviewer (an agent that read only the spec, before implementation) flagged the risks (node re-run on resume, a new merchant message in an interrupted thread is not a resume, async checkpointer). Implemented instead: the graph run ends at the escalation node; the pause is the conversation status (`awaiting_operator`) plus a persistent, idempotent ticket. While paused, `/chat` runs no agent and appends the masked message to the conversation; `POST /operator/tickets/{id}/reply` delivers the reply and reopens the conversation. Same behavior for AC-H1/AC-H2, fewer moving parts, state visible in plain tables. Escalation triggers: router intent `human`, fraud/chargeback words, router confidence < 0.4, verifier rejecting twice.

## 2026-12-13 · End-to-end evaluation with Gemini (T20)

Run 1 (baseline, `evals/results/e2e-run1-baseline-gemini-3.5-flash-lite.json`): **pass@1 30/37 = 0.811**. All security, memory, handoff and out-of-scope cases passed; 5/10 challenge scenarios passed. Failures and what was done:

| Case | Cause | Change |
|---|---|---|
| S05 machine won't connect | Router classified it as a product question, so the merchant's terminal was never checked | router-v4: a problem with the merchant's own machine or sale is account + product |
| S08 decline error | Support called `get_terminal_status` instead of `get_transactions` | support-v2: explicit tool-per-problem guide; tool descriptions say when to use each |
| M02 decline (PT) | Bug: with account + product intents, the follow-up used the generic product query instead of the error code found in the data | `followup_for` now prefers facts from the data (error code, offline machine) over the product query; test added |
| S06, P02 advance | Cited a blog post and the fees page instead of the advance help pages | Title-match boost ×1.3 in retrieval (retrieval MRR 0.791 → 0.869, recall@5 stays 1.00) |
| S10 WhatsApp + Payment Link | Cited the official notice that WhatsApp Business sales moved to the Payment Link, which answers the question but was not in the expected URLs | Expected URLs widened with that page (the only dataset change after seeing results) |
| S04 Pix without a bank account | The sources do not state it plainly; the answer says so but does not mention Get Conta | Kept as a known limitation |

Run 2 (`e2e-run2-…`): **32/37 = 0.865**, challenge 7/10. Run 3 (`e2e-run3-…-verifier-v2`): **34/37 = 0.919**.

- Between runs 2 and 3 only the verifier prompt changed. In the clean-clone demo the verifier rejected S01 twice although passage [6] contained the facts ("Tela grande e touch" vs "large touch screen"): a false negative across languages. verifier-v2 states that faithful translations are supported and to flag only facts absent from every passage. Spot check before run 3: S01 grounded 2/3, S04 3/3 on first verification.
- Variance is the main open issue: S08 passed in run 2 and failed in run 3 (Knowledge said "could not confirm" for the ADQ 1-50 page); S01 passed the code checks in run 3 with a weak answer. Code-graded checks do not measure answer quality; next steps are pass^3 and a calibrated LLM judge.
- Clean-clone test: a `--no-cache` build first failed on a PyPI download timeout inside Colima (network); `UV_HTTP_TIMEOUT=120` added; the rebuild from the final commit passed, and `make demo` answered all 10 scenarios in degraded mode (no key) and in full mode (key).

## 2026-12-13 · After an internal code review

- Fixed with failing-first tests: follow-up lost the error code when a tool ran twice (S08 run 3 — a bug, previously misread as variance); operator turns sent with an invalid role (resumed conversations fell to degraded mode); history now reaches Knowledge and the Synthesizer; guard on normalized text with wider patterns and CNPJ/e-mail/phone masking; tool batch capped at 4; escalation keeps Support's answer; Knowledge refusal detected by code (offers a human); router plan respected in both directions.
- Held-out retrieval with the router's rewrite: recall@5 1.00, MRR 1.00 (glossary path: 0.875 / 0.646).
- pass^3 attempt invalid: free-tier quota of 500 requests/day for gemini-3.5-flash-lite exhausted (HTTP 429); 27/30 answers degraded. To rerun after the quota resets: `uv run python -m evals.run_eval --only S01,S02,S03,S04,S05,S06,S07,S08,S09,S10 --repeat 3`.
- pass^3 measured with a new key (2026-12-14 00:37, 30/30 full mode): **pass^3 5/10**, pass@1 0.8 / 0.7 / 0.5. New finding: S03 and S08 each failed once because the Knowledge answer had no `[n]` citation, so `sources` was empty although the content was right.
