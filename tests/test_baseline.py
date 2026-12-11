"""Naive grep baseline: term parsing, whole-word counting and ranking."""

from __future__ import annotations

from pathlib import Path

from gutensearch import baseline
from gutensearch.baseline import GrepHit


def write(dir_: Path, name: str, text: str) -> None:
    (dir_ / name).write_text(text, encoding="utf-8")


def test_query_terms_lowercase_dedup_keep_stopwords() -> None:
    assert baseline.query_terms("The WHALE the whale  Ahab") == ["the", "whale", "ahab"]
    assert baseline.query_terms("   ") == []


def test_count_is_case_insensitive_and_whole_word() -> None:
    pat = baseline.term_pattern(["whale", "the"])
    text = "The whale, WHALE; whales there whale-boat other the"
    # whale x2 + whale (in whale-boat) + The + the; not whales/there/other
    assert baseline.count_matches(text, pat) == 5


def test_count_handles_terms_that_are_prefixes_and_regex_chars() -> None:
    pat = baseline.term_pattern(["a", "a.b"])
    assert baseline.count_matches("a a.b axb", pat) == 2
    assert baseline.count_matches("anything", None) == 0
    assert baseline.term_pattern([]) is None


def test_rank_orders_by_score_then_id_and_drops_zero() -> None:
    hits = baseline.rank([(5, 3), (2, 3), (9, 0), (1, 7)], k=10)
    assert hits == [GrepHit(1, 7), GrepHit(2, 3), GrepHit(5, 3)]
    assert baseline.rank([(1, 1), (2, 2)], k=1) == [GrepHit(2, 2)]
    assert baseline.rank([(1, 1)], k=0) == []


def test_list_books_sorted_and_ignores_non_numeric(tmp_path: Path) -> None:
    write(tmp_path, "20.txt", "x")
    write(tmp_path, "3.txt", "x")
    write(tmp_path, "notes.txt", "x")
    write(tmp_path, "manifest.json", "{}")
    assert [b for b, _ in baseline.list_books(tmp_path)] == [3, 20]


def test_search_ranks_by_total_count(tmp_path: Path) -> None:
    write(tmp_path, "1.txt", "whale whale ship")
    write(tmp_path, "2.txt", "Whale ship ship ship")
    write(tmp_path, "3.txt", "nothing here")
    books = baseline.list_books(tmp_path)
    assert baseline.search(books, "whale ship") == [GrepHit(2, 4), GrepHit(1, 3)]
    assert baseline.search(books, "whale whale") == [GrepHit(1, 2), GrepHit(2, 1)]
    assert baseline.search(books, "kraken") == []
    assert baseline.search(books, "") == []


def test_search_on_fixture_books(raw_corpus: Path) -> None:
    books = baseline.list_books(raw_corpus)
    assert len(books) == 6
    top = baseline.search(books, "Ahab")
    assert top[0].book_id == 2701
