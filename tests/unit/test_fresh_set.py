"""The fresh set must be new: no near-duplicate of an older set, also across EN/PT."""

import json
import re
import unicodedata
from pathlib import Path

from app.rag.glossary import to_portuguese_query

ROOT = Path(__file__).resolve().parents[2]
OLDER = [
    "dataset.jsonl",
    "sealed_test.jsonl",
    "attacks.jsonl",
    "retrieval_heldout.jsonl",
    "retrieval_offtopic.jsonl",
]
ANCHOR = re.compile(r"\b(?:ADQ|IDL|S)\s?-?\d[\d-]*\b|\bT-\d{4}-[A-Z]\b|\d+,\d{2}|\d{4} \d{4}", re.I)


def _load(name):
    return [json.loads(line) for line in (ROOT / "evals" / name).open(encoding="utf-8")]


def _words(text: str) -> set[str]:
    """Tokens of the text plus the glossary's Portuguese terms, so a translation still matches."""
    text = unicodedata.normalize("NFKD", to_portuguese_query(text).lower())
    text = "".join(c for c in text if not unicodedata.combining(c))
    return set(re.findall(r"[a-z0-9]+", text))


def test_fresh_cases_are_not_near_duplicates_of_older_sets():
    fresh = _load("fresh_set.jsonl")
    older = [(c["id"], c.get("message") or c.get("query")) for n in OLDER for c in _load(n)]
    close = []
    for case in fresh:
        mine = _words(case["message"])
        anchors = {a.upper() for a in ANCHOR.findall(case["message"])}
        for oid, text in older:
            theirs = _words(text)
            if len(mine & theirs) / len(mine | theirs) >= 0.5:
                close.append((case["id"], oid, "words"))
            if anchors & {a.upper() for a in ANCHOR.findall(text)}:
                close.append((case["id"], oid, "same code or value"))
    assert not close, close


def test_fresh_product_cases_expect_pages_that_exist():
    urls = {json.loads(line)["url"] for line in (ROOT / "data/raw/pages.jsonl").open()}
    missing = [
        (c["id"], u)
        for c in _load("fresh_set.jsonl")
        for u in c["expect"].get("urls_any", [])
        if u not in urls
    ]
    assert not missing, missing
