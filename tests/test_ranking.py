"""Tests of BM25 ranking and snippets: hand-computed scores, ordering, spans."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from gutensearch.index import Index, build_index
from gutensearch.ranking import (
    ELLIPSIS,
    Hit,
    bm25_scores,
    idf,
    make_snippet,
    query_terms,
    search,
)
from gutensearch.tokenizer import normalize


def _index(docs: list[list[str]], paths: list[str] | None = None) -> Index:
    index = Index()
    for i, terms in enumerate(docs):
        path = paths[i] if paths else f"/nonexistent/{i}.txt"
        index.add(100 + i, f"Title {i}", f"Author {i}", path, terms)
    return index


# N = 3, lengths 3, 6, 3 -> avgdl = 4.
SMALL = [
    ["whale", "whale", "sea"],
    ["whale", "ship", "sea", "sea", "storm", "night"],
    ["ship", "night", "storm"],
]


# --- BM25 scores --------------------------------------------------------------------------


def test_idf_formula() -> None:
    # N=3, df=2: ln(1 + 1.5 / 2.5) = ln(1.6)
    assert idf(3, 2) == pytest.approx(math.log(1.6), abs=1e-12)
    assert idf(10, 10) > 0  # term in every doc still has a positive idf


def test_bm25_single_term_hand_computed() -> None:
    # Doc 0: tf=2, len=3, avgdl=4 -> norm = 1 - 0.75 + 0.75 * 3/4 = 0.8125
    # score = ln(1.6) * 2 * 2.2 / (2 + 1.2 * 0.8125) = 0.470003629... * 4.4 / 2.975
    expected = 0.6951314180441133
    hits = search(_index(SMALL), "whale", snippets=False)
    assert hits[0].doc_id == 0
    assert abs(hits[0].score - expected) < 1e-9


def test_bm25_two_terms_hand_computed() -> None:
    # Doc 1: len=6 -> norm = 0.25 + 0.75 * 6/4 = 1.375, k1 * norm = 1.65
    # whale tf=1: ln(1.6) * 2.2 / 2.65; sea tf=2: ln(1.6) * 4.4 / 3.65 (both df=2)
    expected = 0.9567714096509212
    scores = bm25_scores(_index(SMALL), ["whale", "sea"])
    assert abs(scores[1] - expected) < 1e-9
    assert set(scores) == {0, 1}  # doc 2 has neither term


def test_custom_k1_b() -> None:
    # b = 0: no length normalisation; tf=2: ln(1.6) * 2 * 3 / (2 + 2) with k1 = 2
    scores = bm25_scores(_index(SMALL), ["whale"], k1=2.0, b=0.0)
    assert abs(scores[0] - math.log(1.6) * 6 / 4) < 1e-9


# --- ordering and edge cases -------------------------------------------------------------


def test_more_occurrences_rank_higher_at_equal_length() -> None:
    index = _index([
        ["whale", "ship", "sea", "storm"],
        ["whale", "whale", "whale", "storm"],
        ["night", "ship", "sea", "storm"],
    ])
    hits = search(index, "whale", snippets=False)
    assert [h.doc_id for h in hits] == [1, 0]
    assert hits[0].score > hits[1].score


def test_length_normalisation_lowers_long_doc() -> None:
    filler = ["filler"] * 50
    index = _index([["whale", *filler], ["whale", "sea"], ["night", "sea"]])
    hits = search(index, "whale", snippets=False)
    assert [h.doc_id for h in hits] == [1, 0]
    assert hits[0].score > hits[1].score


def test_ties_broken_by_doc_id() -> None:
    index = _index([["sea", "night"], ["whale", "ship"], ["whale", "ship"]])
    assert [h.doc_id for h in search(index, "whale", snippets=False)] == [1, 2]


def test_k_caps_results() -> None:
    index = _index([["whale", f"w{i}"] for i in range(12)])
    assert len(search(index, "whale", snippets=False)) == 10
    assert len(search(index, "whale", k=3, snippets=False)) == 3
    assert search(index, "whale", k=0, snippets=False) == []


@pytest.mark.parametrize("query", ["", "   ", "?!", "the of and", "zzzunknown", "a"])
def test_empty_or_unknown_queries_return_nothing(query: str) -> None:
    assert search(_index(SMALL), query) == []


def test_unknown_term_does_not_change_scores() -> None:
    index = _index(SMALL)
    plain = search(index, "whale", snippets=False)
    mixed = search(index, "whale zzzunknown", snippets=False)
    assert [(h.doc_id, h.score) for h in plain] == [(h.doc_id, h.score) for h in mixed]


def test_repeated_query_terms_are_deduplicated() -> None:
    assert query_terms("Whale whale WHALE sea whale's") == ["whale", "sea"]
    index = _index(SMALL)
    once = search(index, "whale sea", snippets=False)
    twice = search(index, "whale whale sea", snippets=False)
    assert [(h.doc_id, h.score) for h in once] == [(h.doc_id, h.score) for h in twice]


def test_empty_index() -> None:
    assert search(Index(), "whale") == []


def test_hit_metadata_and_frozen() -> None:
    hit = search(_index(SMALL), "storm", snippets=False)[0]
    assert isinstance(hit, Hit)
    assert (hit.book_id, hit.title, hit.author) == (100 + hit.doc_id, f"Title {hit.doc_id}",
                                                   f"Author {hit.doc_id}")
    with pytest.raises(AttributeError):
        hit.score = 0.0  # type: ignore[misc]


# --- snippets ----------------------------------------------------------------------------


def _assert_spans_are_matches(snippet: str, spans: list[tuple[int, int]], terms: set[str]) -> None:
    assert spans == sorted(spans)
    for (s, e), nxt in zip(spans, [*spans[1:], (len(snippet) + 1, 0)], strict=True):
        assert 0 <= s < e <= len(snippet)
        assert e <= nxt[0]
        assert normalize(snippet[s:e]) in terms


def test_snippet_spans_point_at_matches_short_text() -> None:
    text = "Captain  Ahab's ship\nhunted the WHITE whale; the whale-boat sank."
    snippet, spans = make_snippet(text, ["whale", "ahab"], window=30)
    assert snippet == "Captain Ahab's ship hunted the WHITE whale; the whale-boat sank."
    assert [snippet[s:e] for s, e in spans] == ["Ahab", "whale", "whale"]
    _assert_spans_are_matches(snippet, spans, {"whale", "ahab"})


def test_snippet_picks_densest_window() -> None:
    filler = " ".join(f"word{i}" for i in range(100))
    dense = "whale sea whale ship whale"
    text = f"whale {filler} {dense} {filler} sea"
    snippet, spans = make_snippet(text, ["whale", "sea"], window=10)
    assert dense in snippet
    assert snippet.startswith(ELLIPSIS + " ") and snippet.endswith(" " + ELLIPSIS)
    assert len(snippet.replace(ELLIPSIS, "").split()) == 10
    assert [snippet[s:e] for s, e in spans] == ["whale", "sea", "whale", "whale"]


def test_snippet_prefers_more_distinct_terms() -> None:
    filler = " ".join(f"word{i}" for i in range(50))
    text = f"whale whale whale whale {filler} whale sea {filler}"
    snippet, spans = make_snippet(text, ["whale", "sea"], window=5)
    assert {snippet[s:e] for s, e in spans} == {"whale", "sea"}


def test_snippet_window_clamped_at_end() -> None:
    text = " ".join(f"word{i}" for i in range(40)) + " whale"
    snippet, spans = make_snippet(text, ["whale"], window=10)
    assert snippet.startswith(ELLIPSIS) and not snippet.endswith(ELLIPSIS)
    assert snippet.endswith("whale")
    assert len(snippet.replace(ELLIPSIS, "").split()) == 10
    assert [snippet[s:e] for s, e in spans] == ["whale"]


def test_snippet_no_match_and_empty_text() -> None:
    assert make_snippet("", ["whale"]) == ("", [])
    snippet, spans = make_snippet("just some words here", ["whale"], window=2)
    assert snippet == "just some " + ELLIPSIS and spans == []


def test_snippet_unicode_offsets() -> None:
    text = "Le café́ de la Straße, CAFÉ noir."
    snippet, spans = make_snippet(text, ["cafe", "strasse"])
    assert [normalize(snippet[s:e]) for s, e in spans] == ["cafe", "strasse", "cafe"]


@pytest.fixture
def corpus_index(raw_corpus: Path) -> Index:
    return build_index(raw_corpus, raw_corpus / "catalog.csv")


def test_search_on_fixture_corpus(corpus_index: Index) -> None:
    hits = search(corpus_index, "white whale Ahab")
    assert hits and hits[0].title == "Moby Dick; Or, The Whale"
    top = hits[0]
    assert top.book_id == 2701 and top.author == "Herman Melville"
    assert "Ahab hunted the white whale" in top.snippet
    assert "END OF THE PROJECT" not in top.snippet  # boilerplate stripped (D-002)
    _assert_spans_are_matches(top.snippet, top.spans, {"white", "whale", "ahab"})
    assert [top.snippet[s:e] for s, e in top.spans][-3:] == ["Ahab", "white", "whale"]
    for hit in hits:
        _assert_spans_are_matches(hit.snippet, hit.spans, {"white", "whale", "ahab"})


def test_missing_source_gives_empty_snippet(corpus_index: Index, raw_corpus: Path) -> None:
    (raw_corpus / "2701.txt").unlink()
    hit = search(corpus_index, "whale")[0]
    assert hit.book_id == 2701 and hit.snippet == "" and hit.spans == []
