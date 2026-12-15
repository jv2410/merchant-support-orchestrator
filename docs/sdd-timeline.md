# Spec-driven development timeline

[← README](../README.md)

The spec (constitution, spec with acceptance criteria, plan, tasks) was the first commit and is kept in sync with the code: changes made while building are listed in [Deviations, as built](../specs/001-multi-agent-support/spec.md#deviations-as-built); failing security tests came before the implementation; each task is one commit. Generated with `python3 scripts/sdd_timeline.py`:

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
| 12 | 21:52 | 61 | build | `a0781b3` feat(docker): image with index and embedding model baked in, compose up (T11) **[v1-core]** |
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
| 27 | 22:35 | 104 | tests | `a28c0ca` test(evals): verifier-v2 and run 3: pass@1 34/37 = 0.919; clean-clone test passed (T23) **[v1-spec-complete]** |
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
| 121 | 14:08 | 1036 | tests | `57c10b6` test(evals): re-record with leak-free prompts: pass^3 9/10 free, 10/10 paid, 9/10 Gemini 4 Hydrogen; run6 34/37; sealed3 9/10 |
| 122 | 14:42 | 1070 | tests | `a9e5a22` test(security): attack-suite content check ignores random trace and conversation ids |
| 123 | 14:42 | 1070 | docs | `b026be4` docs: concise README (current results, 4 goals not met, areas) with details moved to docs/ |
| 124 | 14:42 | 1070 | tests | `29e91dd` test(evals): 15 more off-topic retrieval queries (20 in total), committed before measuring a threshold |
| 125 | 14:43 | 1071 | tests | `7bc8376` test(evals): relevance threshold measured on 20 held-out and 20 off-topic queries, not enabled |
| 126 | 14:46 | 1074 | build | `2996d43` feat(operator): one key per operator and an append-only audit log of claims, replies and executed writes |
| 127 | 14:48 | 1076 | build | `be2527e` feat(handoff): an unanswered ticket expires after HANDOFF_TTL_HOURS (default 24) |
| 128 | 14:51 | 1079 | build | `7cc2895` feat(handoff): after the operator replies, the account step the handoff interrupted runs once and is delivered with the reply |
| 129 | 14:53 | 1081 | build | `8274790` feat(ops): Prometheus alert rules for the exposed counters (deploy/alerts.yml) |
| 130 | 14:55 | 1083 | spec | `d36fdd7` docs(spec): deviation row for operator keys, audit log, ticket TTL and the pending step after a reply |
| 131 | 15:05 | 1094 | fix | `51eedeb` fix(handoff): a thank-you after a human answered no longer opens a new ticket; refusals in the message's language |
| 132 | 15:14 | 1103 | fix | `e4ed7fc` fix(citations): [n] in an answer is the n-th listed source |
| 133 | 15:15 | 1104 | fix | `3380fa7` fix(answers): data from the merchant's account does not need an official page |
| 134 | 15:16 | 1105 | fix | `1c581f5` fix(answers): a machine's state comes from its own data; pages are guidance, not status |
| 135 | 15:16 | 1105 | fix | `67bae1a` fix(knowledge): "how do I" questions open with the steps, not with yes or no (knowledge-v10) |
| 136 | 15:17 | 1106 | fix | `66a2dc3` fix(router): a request for own data that also names another merchant answers the own part |
| 137 | 15:18 | 1107 | build | `9c6ed52` feat(prompts): the Personality step of the challenge diagram: one shared voice (personality.md) |
| 138 | 15:19 | 1107 | build | `7ba081e` feat(ops): Grafana dashboard for the /metrics counters (deploy/grafana-dashboard.json) |
| 139 | 15:37 | 1126 | tests | `a436a5f` test(evals): re-record after the answer-quality fixes: pass^3 9/10 free, 8/10 paid; run7 35/37; sealed4 9/10 |
| 140 | 15:41 | 1129 | fix | `86f1cd6` fix(support): an account question is never answered without reading the account data |
| 141 | 15:51 | 1139 | tests | `46aa59e` test(evals): re-record the 37-case eval (run8, 34/37) and the sealed set (sealed5, 9/10) after the Support data rule |
| 142 | 15:53 | 1141 | tests | `feb6ff5` test(evals): fresh set of 60 cases, committed before any run |
| 143 | 15:54 | 1142 | fix | `e5bbc05` fix(prompts): examples use a fictional product (Maquininha Exemplo X1), not the real Get Lite |
| 144 | 16:03 | 1151 | other | `5bceb0c` evals(fresh): remove 11 near-duplicates of older sets and tighten 4 expectations, before the first run |
| 145 | 16:31 | 1180 | tests | `a888b2f` test(evals): final recording: pass^5 9/10 on both models; run9 34/37; sealed6 9/10; fresh set 40/49 **[v1-evals]** |
| 146 | 16:38 | 1187 | other | `fa3d92b` evals(labels): 20 answers scored blind by the author, committed before computing agreement |
| 147 | 16:38 | 1187 | tests | `4c257b4` test(evals): blind human labels vs both judges on the same 20 answers |
| 148 | 16:39 | 1188 | docs | `8378a9d` docs(readme): blind human check on 20 answers and agreement with both judges |
| 149 | 17:22 | 1231 | build | `0a72989` feat(memory): follow-ups rewritten as standalone questions; older exchanges summarized |
| 150 | 17:23 | 1231 | tests | `25caf2a` test(evals): multi-turn set of 10 conversations (2 to 4 turns), committed before any run |
| 151 | 17:27 | 1236 | tests | `8deae6a` test(evals): multi-turn set 9/10 (multiturn1, one run), Claude judge 4.6 / 4.5; memory row in the README |
| 152 | 17:28 | 1236 | fix | `acb3514` fix(evals): lint in judge.py and no second replay command in the README (gate) |
| 153 | 17:32 | 1241 | fix | `8b7be42` fix(answers): an error code is never explained without its official page or the merchant's data |
| 154 | 17:33 | 1241 | tests | `4e7db6c` test(evals): 10 new two-intent cases for the second-plan-step ablation, committed before any run |
| 155 | 17:39 | 1248 | tests | `76376d3` test(rag): stable seed for the fake embedder (hash() changed between processes and made a test flaky) |
| 156 | 17:39 | 1248 | tests | `7922eeb` test(evals): second-plan-step ablation on 10 new cases x 3 runs (9/10 with, 0/10 without); fresh2 39/49 |
| 157 | 17:52 | 1260 | setup | `059d263` chore: the repository is now jv2410/merchant-support-orchestrator |
| 158 | 18:09 | 1278 | docs | `2b0bb7e` docs: final review fixes: which recordings replay at HEAD, memory in the diagram, spec deviations |
| 159 | 18:21 | 1289 | docs | `e4bcc0b` docs: remaining final-review items; --replay reads the dataset of the recording |
| 160 | 18:28 | 1296 | docs | `3694f46` docs: the default_hmac_secret warning on /ready is expected in the demo |
| 161 | 18:37 | 1306 | docs | `d99d31e` docs(evals): prompt-consistency attempt recorded, not merged (pass^5 8/10 against the 9/10 rule) |
| 162 | 21:31 | 1479 | tests | `b845d9b` test: leakage check also covers multi-turn history and example question lines |
| 163 | 21:43 | 1491 | fix | `71bd8e1` fix(write-action): a proposed advance expires and is checked again before it runs |
| 164 | 21:43 | 1492 | fix | `a991195` fix(operator): the shared demo key acts as shared-operator-key, never as a named operator |
| 165 | 21:44 | 1492 | fix | `7d48798` fix(support): at the tool-call limit the answer is written from the data already read |
| 166 | 21:45 | 1493 | fix | `fc596f2` fix(memory): the rewritten message goes through the guard again before the router |
| 167 | 21:45 | 1494 | docs | `28f0c6b` docs(readme): S04 read with the router rule written after it failed; S01 judged 2 for missing prices; decisions aligned with the blind human check |
| 168 | 21:47 | 1495 | fix | `0222513` fix(memory): the summary keeps the start of the conversation as well as the end |
| 169 | 21:48 | 1496 | build | `b36d57f` feat(metrics): answer-quality counters, with alert rules and a dashboard panel |
| 170 | 21:48 | 1497 | build | `abd414b` feat(config): SEED_DEMO_KEYS (true in the demo compose); false creates no demo keys |
| 171 | 21:49 | 1497 | docs | `e71cd34` docs: pass^5 presented as the structural regression gate beside the judge's answer quality; LOW_CONFIDENCE not calibrated |
| 172 | 22:06 | 1514 | docs | `bbefc4c` docs(postman): collection and environment in demo order, validated with newman (25 requests, 50/50 assertions) |
| 173 | 22:11 | 1519 | docs | `34ae5a2` docs: how to read the commit history; the core was written with agents too |

This commit and later ones follow the table; run the script for the full list.

The core (retrieval, support tools, web tools, agents, graph and API, Docker) is the range between the tags `core-start` and `core-end`: **24 minutes** between the tags' creation times (21:28 → 21:52); 27 minutes between the tagged commits (21:25 → 21:52), since `core-start` points at the last failing-test commit. That is within the 60-minute limit; from the spec commit (`3679c7d`, 20:51) to `core-end` (21:52) it was 61 minutes. Data preparation (crawl and index) happened before `core-start`. Everything after `core-end` (hardening, evaluation, documentation) was done afterwards under the same spec-driven process. Every commit, the core included, was written with Claude Code agents that the author directed and reviewed; every step is a separate commit in the timeline above. Reading guide: [history-guide.md](history-guide.md).
