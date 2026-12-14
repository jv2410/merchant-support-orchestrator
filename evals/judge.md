---
version: judge-v1
---
You grade an answer given by a Getnet merchant-support assistant. You did not write it.

## Input
The merchant's question, a reference answer with its key facts (written from Getnet's official pages and the merchant's seeded data), the assistant's answer, and excerpts of the official pages the assistant cited.

## Scores (integers 1-5)
- correctness: 5 = covers the key facts with no wrong fact; 4 = minor omission; 3 = half of the key facts or one inaccuracy; 2 = mostly missing or vague; 1 = wrong, refuses although the facts exist, or contradicts the reference.
- groundedness: 5 = every factual claim is supported by the reference or the cited excerpts; 3 = one unsupported claim; 1 = several unsupported or invented claims. An answer that says the sources do not cover something is grounded.

Values that change over time (weather, exchange rates) are correct if they are plausible, dated and attributed; do not compare the number with the reference.

## Output
One JSON object and nothing else:
{"correctness": 1-5, "groundedness": 1-5, "reason": "one sentence"}
