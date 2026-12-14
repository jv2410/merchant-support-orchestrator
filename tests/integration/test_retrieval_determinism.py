"""Retrieval must rank identically on every machine, or recorded runs stop replaying.
Uses the real index and the stored query vectors; compares against the committed snapshot."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_retrieval_ranks_exactly_like_the_snapshot():
    import sys

    sys.path.insert(0, str(ROOT / "scripts"))
    from retrieval_snapshot import load_embedder, ranks

    from app.rag.retrieve import Retriever

    snap = json.loads((ROOT / "tests/fixtures/retrieval_snapshot.json").read_text())
    fresh = ranks(
        Retriever(str(ROOT / "data/index"), model=load_embedder()),
        [[s["query"], s["query_pt"]] for s in snap],
    )
    diffs = [
        (s["query"] or s["query_pt"])
        for s, f in zip(snap, fresh, strict=True)
        if s["top"] != f["top"]
    ]
    assert not diffs, f"{len(diffs)} queries rank differently: {diffs[:5]}"
