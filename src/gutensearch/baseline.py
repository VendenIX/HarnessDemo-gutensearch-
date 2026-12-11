"""Naive grep-like baseline: no index, every book is rescanned for every query.

Definition (fixed before the benchmark, see EXP-002):

- query terms are the distinct, lowercased, whitespace-separated tokens of the query
  (no tokenizer, no stopword removal: this is what a user typing ``grep -iwo`` would get);
- for each ``<raw_dir>/<id>.txt`` the whole file is read and decoded
  (:func:`gutensearch.download.decode`), then whole-word, case-insensitive occurrences of every
  term are counted;
- score = total count over all terms; books with score 0 are dropped;
- ranking is by score descending, then Gutenberg id ascending (deterministic ties).
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from gutensearch.download import decode


@dataclass(frozen=True)
class GrepHit:
    book_id: int
    score: int


def list_books(raw_dir: str | os.PathLike[str]) -> list[tuple[int, Path]]:
    """The ``(book_id, path)`` of every ``<id>.txt`` in ``raw_dir``, sorted by id.

    This is the baseline's whole "preparation" step. Files whose stem is not an integer are
    ignored.
    """
    books = []
    for path in Path(raw_dir).glob("*.txt"):
        if path.stem.isdigit():
            books.append((int(path.stem), path))
    books.sort()
    return books


def query_terms(query: str) -> list[str]:
    """Distinct lowercased whitespace-separated terms, in first-seen order."""
    return list(dict.fromkeys(query.lower().split()))


def term_pattern(terms: Sequence[str]) -> re.Pattern[str] | None:
    """One case-insensitive whole-word regex matching any of ``terms`` (None if empty)."""
    if not terms:
        return None
    # Longest first so that alternation does not stop at a shorter prefix.
    alternatives = "|".join(re.escape(t) for t in sorted(terms, key=len, reverse=True))
    return re.compile(rf"(?<!\w)(?:{alternatives})(?!\w)", re.IGNORECASE)


def count_matches(text: str, pattern: re.Pattern[str] | None) -> int:
    """Total number of non-overlapping whole-word matches of ``pattern`` in ``text``."""
    if pattern is None:
        return 0
    return sum(1 for _ in pattern.finditer(text))


def rank(scores: Iterable[tuple[int, int]], k: int = 10) -> list[GrepHit]:
    """Top ``k`` of ``(book_id, score)`` pairs: score desc, id asc, zero scores dropped."""
    if k <= 0:
        return []
    kept = [(book_id, score) for book_id, score in scores if score > 0]
    kept.sort(key=lambda pair: (-pair[1], pair[0]))
    return [GrepHit(book_id, score) for book_id, score in kept[:k]]


def search(
    books: Sequence[tuple[int, Path]], query: str, k: int = 10
) -> list[GrepHit]:
    """Scan every book of ``books`` (from :func:`list_books`) and return the top ``k``."""
    pattern = term_pattern(query_terms(query))
    if pattern is None or k <= 0:
        return []
    scores = []
    for book_id, path in books:
        text = decode(path.read_bytes())
        scores.append((book_id, count_matches(text, pattern)))
    return rank(scores, k)
