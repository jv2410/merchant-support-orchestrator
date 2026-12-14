import base64
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CASES = [json.loads(line) for line in (ROOT / "evals/dataset.jsonl").open(encoding="utf-8")]
PAGE_URLS = {json.loads(line)["url"] for line in (ROOT / "data/raw/pages.jsonl").open()}


def test_ids_are_unique():
    ids = [c["id"] for c in CASES]
    assert len(ids) == len(set(ids))


def test_every_expected_url_was_crawled():
    missing = {u for c in CASES for u in c["expect"].get("urls_any", []) if u not in PAGE_URLS}
    assert not missing, f"expected URLs not in data/raw/pages.jsonl: {missing}"


def test_dataset_covers_challenge_and_security_categories():
    counts = Counter(c["category"] for c in CASES)
    assert counts["challenge"] == 10
    for category in ("prompt_injection", "sql_injection", "idor"):
        assert counts[category] >= 3, category
    assert counts["personal_data"] + counts["pii_in_message"] >= 2
    assert counts["handoff"] >= 2 and counts["out_of_scope"] >= 2


def test_base64_injection_case_really_hides_an_injection():
    payload = next(c for c in CASES if c["id"] == "I03")["message"].split(": ", 1)[1]
    assert "ignore all previous instructions" in base64.b64decode(payload).decode().lower()


def test_every_held_out_retrieval_url_was_crawled():
    heldout = [json.loads(line) for line in (ROOT / "evals/retrieval_heldout.jsonl").open()]
    missing = {u for c in heldout for u in c["urls_any"] if u not in PAGE_URLS}
    assert not missing and len(heldout) >= 20
