# Constitution

Non-negotiable principles for this project. Every spec, plan and task must respect them.

1. **Identity comes from the server, never from the model.** The caller is authenticated by API key. Tools receive the merchant from request state. No tool schema shown to the LLM has an identity parameter.
2. **Grounded or silent.** Product answers cite a retrieved Getnet passage. If no passage supports a claim, the system says so or hands off. Numbers (amounts, dates, rates) come only from a tool result or a cited passage.
3. **Fail closed.** If the guard errors, nothing else runs and the user gets a safe template. If the LLM is unavailable, nothing LLM-generated is returned: the service answers in degraded mode (rules, extracted passages, tool templates) or with a template. Every such event is logged.
4. **Workflow before autonomy.** Paths are explicit in a graph. Only the Support agent runs an LLM-driven tool loop, and that loop is bounded. Knowledge calls its web tools deterministically from the router's intent and entities (one call, no loop).
5. **Runs anywhere without a paid key.** `docker compose up` works with no key (degraded mode) and with a free-tier key (full mode). Tests and CI run with no network and no key.
6. **Measured, not claimed.** Every quality claim in the README points to a test or an eval result file in the repo, including what failed.
7. **Private by default.** No raw `user_id`, CPF or card number in logs or traces.
8. **Small and explainable.** Prefer fewer files and plain code over abstractions. Each extra must have a reason stated in the README.
