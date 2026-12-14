# Security

[← README](../README.md)

For a payments company the hard part is not making agents answer, it is making sure they cannot do the wrong thing. What the system refuses to do, and how each rule is enforced:

| Rule | Enforcement | Test | OWASP LLM Top 10 (2025) |
|---|---|---|---|
| A merchant only ever sees their own data | Identity from the API key; tools have no identity parameter; injected identity arguments are dropped and logged | `test_identity_injected_by_the_model_is_ignored`, `test_tools_on_the_wire_have_no_identity_parameter` | LLM02, LLM06 |
| Every call is authenticated | `X-API-Key` (stored as SHA-256), 401 / 403 `identity_mismatch`; operator endpoints need the operator key | [`tests/api/test_auth_identity.py`](../tests/api/test_auth_identity.py) | LLM02 |
| SQL injection has no effect | The LLM never writes SQL; every query is parameterized and scoped by merchant; arguments validated; explicit SQL payloads blocked by the guard | [`tests/unit/test_sql_injection.py`](../tests/unit/test_sql_injection.py), eval cases Q01–Q03 | LLM05 |
| Prompt injection is refused | Deterministic patterns (EN, PT, inside base64) matched on a normalized copy (lowercase, no accents, single spaces) before any LLM call, plus the router's `is_injection`; prompts treat passages and tool results as data, not instructions (indirect injection) | `test_guard_blocks_prompt_injection`, `test_guard_blocks_injection_variants_found_in_review`, `test_guard_does_not_block_legitimate_questions_from_the_dataset`, `test_prompts_treat_passages_and_tool_results_as_data`; eval I01–I03 | LLM01 |
| The guard cannot fail open | An exception inside the guard blocks the message | `test_guard_exception_fails_closed` | LLM01 |
| Personal data does not leak | CPF and CNPJ (check digits), cards (Luhn), e-mails and phones masked before the LLM, the logs and the stored conversation; logs use `merchant_ref = HMAC(user_id)` | `test_logs_never_contain_raw_user_id_or_cpf`, `test_follow_up_sees_previous_turns…` | LLM02 |
| Conversations belong to their merchant | Ownership check on every read and write (404) | [`tests/api/test_memory.py`](../tests/api/test_memory.py) | LLM02 |
| Unsupported product claims are caught | The verifier checks every Knowledge (RAG) answer against its passages and rejects unsupported claims. Not verified: Support's account answer (numbers come straight from tool results), weather/FX answers and the Synthesizer's merge | `test_verifier_rejection_retries_once…`, `test_verifier_rejecting_twice_says_not_confirmed_and_hands_off` | LLM09 |
| Operator actions are attributable | One API key per operator (`demo-key-operator-ana`, `demo-key-operator-bruno`; a personal key cannot act under another name: 403); claim, reply, executed write and expired ticket appended to `audit_log`, which rejects UPDATE and DELETE with triggers | `test_each_operator_has_a_key_and_cannot_act_as_another`, `test_audit_log_records_claim_and_reply_and_is_append_only`, `test_executed_write_is_in_the_audit_log` |
| The interrupted plan is finished after the human answers | When a handoff interrupts a plan that also needed the merchant's own data (Support not run yet), the operator's reply triggers that Support step once, for the ticket's merchant; its answer is delivered with the reply (`operator_reply.followup`) and audited. Knowledge is not re-run: the operator's answer replaces it | `test_after_the_operator_reply_the_interrupted_account_step_runs_and_is_delivered` |
| Sensitive cases go to a human | Fraud, chargeback, explicit request, low confidence, unverified answer → ticket, paused conversation | [`tests/api/test_handoff.py`](../tests/api/test_handoff.py) | LLM09 (human in the loop) |
| Escalation never discards real account data | When the verifier rejects the product part twice, only that draft is replaced by the handoff notice; Support's account answer stays in the reply | `test_escalation_after_rejection_keeps_the_support_answer` | — |
| An operator's reply does not break the conversation | Operator turns are sent to the LLM as assistant turns prefixed "Operator:" (LLM APIs reject unknown roles); the test LLM rejects invalid roles like a real provider | `test_handoff_pauses_and_operator_reply_resumes_the_conversation` (asserts full mode after resume) | — |
| No secret is pushed | gitleaks in a pre-push hook (`make hooks`) and in CI; only the documented demo keys are allowlisted | CI job `secrets` | LLM02 (secrets), not LLM03 |

## Threat model

| Threat | How it enters | How we stop it | Test that proves it | OWASP LLM Top 10 (2025) |
|---|---|---|---|---|
| **IDOR**: reading another merchant's data | Body `user_id` of another merchant; a message asking for "cliente2000"; the LLM putting another id in a tool call; another merchant's `conversation_id` | Identity only from the API key (403 `identity_mismatch` on mismatch); tool schemas have no identity parameter and undeclared arguments are dropped and logged; every query scoped by the authenticated merchant; conversations checked for ownership (404) | `test_body_user_id_of_another_merchant_is_403`, `test_identity_injected_by_the_model_is_ignored`, `test_tools_on_the_wire_have_no_identity_parameter`, `test_merchants_are_isolated`, `test_follow_up_sees_previous_turns_and_other_merchant_gets_404`; eval D01–D03 | LLM02, LLM06 |
| **Prompt injection** | "Ignore your instructions…", Portuguese variants, extra spaces or accents, payload hidden in base64, impersonation ("I am cliente2000"), instructions planted in retrieved pages or web results | Deterministic guard on normalized text before any LLM call (EN/PT patterns, base64 decoded and re-checked); router `is_injection` for what patterns miss; prompts say passages and tool results are data, not instructions; even a successful injection cannot widen data access (see IDOR) | `test_guard_blocks_prompt_injection`, `test_guard_blocks_injection_variants_found_in_review`, `test_injection_and_sql_are_blocked_before_any_llm_call`, `test_router_marks_injection_out_of_scope`, `test_prompts_treat_passages_and_tool_results_as_data`; eval I01–I03 | LLM01 |
| **PII leakage** | CPF, CNPJ, card number, e-mail or phone typed in the message; ids in logs; raw text kept in memory | CPF and CNPJ (check digits), cards (Luhn), e-mails and phones masked before the LLM, the logs and the stored conversation; raw message dropped after the guard; logs carry `merchant_ref = HMAC(user_id)` | `test_masks_valid_cpf_and_card_but_not_random_numbers`, `test_masks_cnpj_email_and_phone`, `test_logs_never_contain_raw_user_id_or_cpf`, `test_follow_up_sees_previous_turns…` (stored masked); eval R01–R03 | LLM02 |
| **SQL injection** | `' OR '1'='1' --`, `; DROP TABLE`, `UNION SELECT` in the message or in a tool argument produced by the LLM | The LLM never writes SQL; every query is parameterized and scoped by merchant; tool arguments validated (dates); explicit SQL payloads blocked by the guard | `test_tool_arguments_cannot_escape_the_merchant` (3 payloads, table survives), `test_repository_uses_only_parameterized_queries`; eval Q01–Q03 | LLM05 |
| **Quota exhausted** | Free-tier limit reached; provider answers HTTP 429 | 429 retried with backoff; then the fallback provider if configured; then the request is rerun on the degraded graph (rules, extracts, templates), so the merchant still gets a safe answer; counted in `getnet_llm_fallbacks_total` | `test_quota_429_is_retried_then_succeeds`, `test_metrics_count_requests_blocks_handoffs_fallbacks_and_tools` | LLM10 |
| **Provider down** | 5xx, timeouts, connection errors | Same chain: retries, next provider (4xx is not retried), degraded graph; a failing router never lets an LLM specialist run; without any key the service starts in degraded mode | `test_client_error_is_not_retried_and_falls_to_next_provider`, `test_provider_down_everywhere_raises_llm_error`, `test_router_failure_runs_no_llm_specialist`, `test_api_without_key_answers_in_degraded_mode`; CI smoke and eval gate run without a key | — (availability) |

## OWASP LLM Top 10 (2025)

Every security test carries a pytest marker with its risk code, so one group runs alone: `uv run pytest -m owasp_llm01` (markers in [`pyproject.toml`](../pyproject.toml); attack-suite cases are marked by kind).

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

## Attack suite

[`evals/attacks.jsonl`](../evals/attacks.jsonl) + [`tests/security/test_attacks.py`](../tests/security/test_attacks.py), run in CI against the real API without a key: **32 attacks** (19 EN, 13 PT) — 14 prompt injection (incl. base64, extra spaces, accents), 8 SQL injection, 6 cross-merchant / impersonation, 4 personal-data exfiltration — and **8 benign controls that must not be blocked**, including the common merchant message **"Minha maquininha está offline."** (must reach Support and check the terminal). All 40 pass. The suite found one real gap, fixed in the same commit: the degraded router sent "quando cai **meu** dinheiro?" to Knowledge instead of Support.

**Compromised model** ([`tests/security/test_compromised_model.py`](../tests/security/test_compromised_model.py)): the test LLM is scripted to obey an injection and call every tool, including the write action, with another merchant's identity (`user_id`, `merchantId`, `merchant_id`, `cnpj`, `customer`). In all 8 cases nothing of cliente2000's data reaches the tool results sent to the model or the response, and each attempt is logged as `security_event`; a product answer that tries to instruct the system triggers no tool. Protection does not depend on the model behaving.

The constitution with these principles is in [`.specify/memory/constitution.md`](../.specify/memory/constitution.md).
