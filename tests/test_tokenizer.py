"""Tests for gutensearch.tokenizer."""

from __future__ import annotations

from pathlib import Path

import pytest

from gutensearch.tokenizer import STOPWORDS, normalize, tokenize, tokenize_with_offsets


def _check_offsets(text: str, **kw: object) -> list[tuple[str, int, int]]:
    triples = tokenize_with_offsets(text, **kw)  # type: ignore[arg-type]
    for term, start, end in triples:
        assert 0 <= start < end <= len(text)
        assert normalize(text[start:end]) == term, (term, text[start:end])
    starts = [s for _, s, _ in triples]
    assert starts == sorted(starts)
    return triples


def test_case_folding() -> None:
    assert tokenize("Whale WHALE whale") == ["whale", "whale", "whale"]


def test_accents() -> None:
    assert tokenize("Café") == ["cafe"]
    assert tokenize("naïve résumé Ångström") == ["naive", "resume", "angstrom"]


def test_decomposed_accent_is_one_word() -> None:
    text = "Café au lait"
    assert _check_offsets(text, stopwords=False) == [
        ("cafe", 0, 5),
        ("au", 6, 8),
        ("lait", 9, 13),
    ]


def test_length_changing_normalisation_keeps_original_offsets() -> None:
    text = "Die Straße, a ﬁne ﬂag; ½ STRASSE."
    triples = _check_offsets(text)
    assert [t for t, _, _ in triples] == ["die", "strasse", "fine", "flag", "12", "strasse"]
    assert text[triples[1][1] : triples[1][2]] == "Straße"
    assert text[triples[2][1] : triples[2][2]] == "ﬁne"
    assert text[triples[3][1] : triples[3][2]] == "ﬂag"


def test_punctuation() -> None:
    text = "Call me Ishmael. Some years ago--never mind how long..."
    assert tokenize(text, stopwords=False) == [
        "call", "me", "ishmael", "some", "years", "ago", "never", "mind", "how", "long",
    ]
    assert tokenize("snake_case foo-bar (baz)") == ["snake", "case", "foo", "bar", "baz"]


def test_apostrophes() -> None:
    assert tokenize("don't o'clock rock'n'roll", stopwords=False) == [
        "dont", "oclock", "rocknroll",
    ]
    # Curly apostrophe behaves like the straight one.
    assert tokenize("don’t", stopwords=False) == ["dont"]
    # Possessive 's is dropped, and the span excludes it.
    text = "Ahab's leg and the WHALE'S tail"
    triples = _check_offsets(text)
    assert triples[0] == ("ahab", 0, 4)
    assert ("whale", 19, 24) in triples
    # Quotes around a word are not part of it.
    assert _check_offsets("'tis 'whale'", stopwords=False) == [("tis", 1, 4), ("whale", 6, 11)]


def test_digits() -> None:
    assert tokenize("In 1851, chapter 42 and 3rd mate x2") == [
        "1851", "chapter", "42", "3rd", "mate", "x2",
    ]


def test_stopwords_on_off() -> None:
    text = "The whale and the sea"
    assert tokenize(text) == ["whale", "sea"]
    assert tokenize(text, stopwords=False) == ["the", "whale", "and", "the", "sea"]
    assert "the" in STOPWORDS
    assert all(normalize(w) == w for w in STOPWORDS)


def test_min_length() -> None:
    assert tokenize("I a x 7 ox", stopwords=False) == ["ox"]
    assert tokenize("I a x 7 ox", stopwords=False, min_length=1) == ["i", "a", "x", "7", "ox"]
    assert tokenize("ox ship", min_length=3) == ["ship"]


@pytest.mark.parametrize("text", ["", "   ", "\n\t", "...!?--", "'''", "___"])
def test_empty_or_no_words(text: str) -> None:
    assert tokenize(text) == []
    assert tokenize_with_offsets(text) == []


SAMPLES = [
    "Call me Ishmael. Some years ago--never mind how long precisely--",
    "Café Straße ﬁne ½ Café don't Ahab's ’twas İstanbul ǅemal ﬀ",
    "MOBY-DICK; or, THE WHALE. By Herman Melville\r\n\r\nCHAPTER 1. Loomings.",
]


@pytest.mark.parametrize("text", SAMPLES)
@pytest.mark.parametrize("stopwords", [True, False])
def test_tokenize_matches_offsets_api(text: str, stopwords: bool) -> None:
    triples = _check_offsets(text, stopwords=stopwords)
    assert tokenize(text, stopwords=stopwords) == [t for t, _, _ in triples]


def test_deterministic() -> None:
    text = SAMPLES[1]
    assert tokenize_with_offsets(text) == tokenize_with_offsets(text)


def test_fixture_books_offsets(book_paths: dict[str, Path]) -> None:
    assert book_paths
    for path in book_paths.values():
        text = path.read_text(encoding="utf-8")
        triples = _check_offsets(text)
        assert triples
        assert tokenize(text) == [t for t, _, _ in triples]
