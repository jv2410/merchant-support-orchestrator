"""Citations in an answer are numbered in order of appearance and match the sources list."""

from app.agents.knowledge import renumber
from app.state import Passage


def _passages(n):
    return [
        Passage(n=i, url=f"https://x/{i}", title=f"P{i}", text="t", score=1)
        for i in range(1, n + 1)
    ]


def test_citations_follow_first_appearance_and_passages_match():
    text, passages, n = renumber("A [4]. B [2, 5]. C [4] and [2].", _passages(6))
    assert text == "A [1]. B [2, 3]. C [1] and [2]."
    assert n == 3
    assert [p.url for p in passages[:3]] == ["https://x/4", "https://x/2", "https://x/5"]
    assert [p.n for p in passages] == [1, 2, 3, 4, 5, 6]


def test_a_citation_to_a_missing_passage_is_dropped():
    text, passages, n = renumber("Fact [3]. Other [9].", _passages(3))
    assert text == "Fact [1]. Other." and n == 1 and passages[0].url == "https://x/3"


def test_no_citation_leaves_text_and_order():
    text, passages, n = renumber("Nothing cited.", _passages(2))
    assert (
        text == "Nothing cited."
        and n == 0
        and [p.url for p in passages] == ["https://x/1", "https://x/2"]
    )


def test_final_answer_citations_match_the_sources_list():
    from app.agents.synthesizer import aligned
    from app.state import Source

    sources = [Source(title=f"S{i}", url=f"https://s/{i}") for i in range(1, 4)]
    out = aligned("Account facts. Guidance [3]. More [1].", {"sources": sources})
    assert out["answer"] == "Account facts. Guidance [1]. More [2]."
    assert [s.url for s in out["sources"]] == ["https://s/3", "https://s/1", "https://s/2"]
