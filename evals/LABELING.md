# Manual labels for judge calibration

Fill `correctness` and `groundedness` (integers 1-5) in `evals/manual_labels.csv` for the 10 rows. Each row has the question, the reference answer, the assistant's answer from eval run 3 (the run the LLM judge scored) and the pages it cited. The judge's scores are not in the file on purpose: label blind.

| Score | Correctness | Groundedness |
|---|---|---|
| 5 | Covers the key facts of the reference, nothing wrong | Every factual claim is supported by the reference or the cited pages |
| 4 | Minor omission | — |
| 3 | About half of the key facts, or one inaccuracy | One unsupported claim |
| 2 | Mostly missing or vague | — |
| 1 | Wrong, contradicts the reference, or refuses although the facts exist | Several unsupported or invented claims |

Weather and exchange-rate values change: correct if plausible, dated and attributed. Saying "the sources do not cover X" is grounded.

Then run:

```bash
make agreement
```

It prints, for both judges of run 3 (Gemini and Claude, judge prompt `judge-v2`, shown the cited page excerpts like you), per score, exact agreement, agreement within ±1 and the mean absolute error between the judge and the human labels. Partially filled rows are skipped.
