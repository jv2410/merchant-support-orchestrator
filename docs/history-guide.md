# How to read the commit history

[← README](../README.md)

The history is linear on `main`, one theme per commit, and it was never rewritten after being pushed (no rebase, no force-push). Times are the commit times (-03:00, 13–14 Dec 2026); `docs/sdd-timeline.md` lists every commit.

## Phases

| Phase | Commits | What happened |
|---|---|---|
| Spec | `3679c7d` (20:51) | Constitution, spec with acceptance criteria, plan and tasks, before any code |
| Setup, data and failing security tests | `fc0e8bf` … `257e0d1` (20:54–21:25) | Project scaffold and lockfile, gitleaks pre-push hook, the crawl and the hybrid index (`ea650ff`), the 37-case eval dataset (`9404e28`), and the security tests written to fail first (`257e0d1`, tagged `core-start`) |
| Core | `core-start` (`257e0d1`) .. `core-end` (`a0781b3`, 21:52) | Retrieval, support and web tools, the agents, the graph, the API and the Docker image |
| Hardening (tasks T12–T23) | `a0781b3` .. `a28c0ca` (21:52–22:35, 15 commits) | Handoff, guard, observability, eval runs 1–3, the clean-clone test (T23) |
| Evaluation | `a28c0ca` .. `a888b2f` (to 16:31 on 14 Dec, 118 commits) | Record and replay, the leak fixes, the LLM judges, pass^3 and pass^5, the sealed, fresh and multi-turn sets |
| Documentation and delivery | after `a888b2f` | Review fixes, the memory step and the error-code check, operator and write-action fixes, the repository rename, the Postman collection |

Annotated tags: `v1-spec-complete` (`a28c0ca`: every planned task done and the clean-clone test passed), `v1-core` (`a0781b3`, the same commit as `core-end`), `v1-evals` (`a888b2f`, the final recording of the evaluation).

## Two ways to measure the core time

- **24 minutes** between the creation of the tags `core-start` (21:28) and `core-end` (21:52); 27 minutes between the tagged commits (21:25 → 21:52).
- **61 minutes** from the spec commit (20:51) to `core-end` (21:52), because the scaffold, the crawl and index, the eval dataset and the failing security tests came before `core-start`. The crawl and index are data preparation and are outside the core.

## What GitHub's event log shows

- The repository was created and the `main` branch appeared at 20:57 (-03), right after the scaffold and the pre-push hook.
- The core commits reached GitHub in one push at **21:52:51** (server time), which moved `main` from `257e0d1` (`core-start`) to `a0781b3` (`core-end`).

## Notes, for honesty

- **`9f2d471`** (21:53, 23 s after `core-end`): rewrites the core-end smoke evidence as one JSON response per line. It changes the format of an evidence file, not the code.
- **`41b47c2` and `2399f1e`** (00:45 and 01:19, after `core-end`): a local commit message was reworded before it was pushed, and `2399f1e` updated the commit references in the README to match. No pushed commit was rewritten.
- **Red CI from 03:00 to 03:17** (`0da0f62` … `6d91c5b`): the recorded replay did not reproduce on Linux because retrieval ties broke differently across CPUs. It was fixed with deterministic ranking and stored query embeddings, and CI went green again at `9051ea8`. One more red run, `8deae6a` (17:27), was pushed with the gate failing on lint and was fixed by `acb3514`.
- **Re-recorded evaluations:** the evaluation was recorded again several times (leak fixes, prompt changes, the final five-run measurement). Every recording and every result file is kept, including invalid and reverted ones, and `docs/evaluation.md` says which code each one belongs to.

## Who wrote the code

Every commit, the core included, was written with Claude Code agents working under the spec (each commit carries a `Co-Authored-By: Claude` trailer). The decisions, the review of each change and the measurements are the author's.
