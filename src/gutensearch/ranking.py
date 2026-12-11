"""BM25 ranking and snippets with match spans (library module, contract for cli/web/bench).

API
---
``search(index, query, k=10, *, k1=1.2, b=0.75, snippets=True, window=30) -> list[Hit]``
    Rank the documents of an :class:`gutensearch.index.Index` for a free-text query and return
    at most ``k`` hits, best first (ties broken by ascending internal doc id). Returns ``[]``
    when the query has no indexable term (empty, punctuation, only stopwords), when no query
    term is in the index, or when ``k <= 0``.

``Hit`` (frozen dataclass)
    ``doc_id`` internal doc id (position in ``Index.docs``), ``book_id`` Gutenberg id,
    ``title``, ``author``, ``score`` (BM25, float), ``snippet`` (plain text, no markup) and
    ``spans``: ``list[(start, end)]`` offsets into ``snippet``, one per query-term
    occurrence in it, sorted and non-overlapping. Rendering (ANSI, HTML escaping and
    ``<mark>``) is the caller's job: escape ``snippet`` piece by piece around the spans.

``query_terms(query)``, ``idf(n, df)``, ``bm25_scores(index, terms, k1, b)``,
``make_snippet(text, terms, window=30)`` are public helpers (bench may call
``search(..., snippets=False)`` to time ranking alone).

Scoring
-------
Query terms come from :func:`gutensearch.tokenizer.tokenize` with its defaults (D-001),
**deduplicated** in order of first appearance: "whale whale" scores exactly like "whale"
(decision of gs-rank; BM25 query-term frequency is ignored). For each term ``t`` present in
the index and each document ``d`` containing it::

    idf(t)    = ln(1 + (N - df + 0.5) / (df + 0.5))
    score(d) += idf(t) * tf * (k1 + 1) / (tf + k1 * (1 - b + b * len(d) / avgdl))

Documents without any query term are not returned. Unknown query terms contribute nothing.

Snippets
--------
The source text is read from ``Doc.path`` with the same pipeline as the index
(``strip_boilerplate(decode(bytes))``, D-002), then split into words with
``tokenize_with_offsets(stopwords=False, min_length=1)`` (same word boundaries and
normalisation as the index; stopwords count as words for the window size). The snippet is
the window of ``window`` consecutive words that maximises (number of distinct query terms,
number of query-term occurrences); candidate windows start on a match (or end the text),
earliest on ties. Punctuation glued to the first / last word is kept, whitespace runs are
collapsed to one space, and ``"… "`` / ``" …"`` are added when the window does not start /
end the text. A query-term occurrence is a word whose normalised form is one of the query
terms, so ``normalize(snippet[s:e])`` is a query term for every span. If no word matches,
the first ``window`` words are used. If the source file cannot be read the hit keeps an
empty snippet and no spans.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

from gutensearch.download import decode, strip_boilerplate
from gutensearch.index import Index
from gutensearch.tokenizer import tokenize, tokenize_with_offsets

__all__ = [
    "DEFAULT_B",
    "DEFAULT_K1",
    "DEFAULT_WINDOW",
    "ELLIPSIS",
    "Hit",
    "bm25_scores",
    "idf",
    "make_snippet",
    "query_terms",
    "search",
]

DEFAULT_K1 = 1.2
DEFAULT_B = 0.75
DEFAULT_WINDOW = 30
ELLIPSIS = "…"

_WS_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class Hit:
    """One ranked document (see module docstring for the meaning of each field)."""

    doc_id: int
    book_id: int
    title: str
    author: str
    score: float
    snippet: str = ""
    spans: list[tuple[int, int]] = field(default_factory=list)


def query_terms(query: str) -> list[str]:
    """Tokenizer-default terms of ``query``, deduplicated in order of first appearance."""
    return list(dict.fromkeys(tokenize(query)))


def idf(n: int, df: int) -> float:
    """BM25 idf: ``ln(1 + (N - df + 0.5) / (df + 0.5))`` (always positive)."""
    return math.log(1.0 + (n - df + 0.5) / (df + 0.5))


def bm25_scores(
    index: Index,
    terms: list[str],
    k1: float = DEFAULT_K1,
    b: float = DEFAULT_B,
) -> dict[int, float]:
    """BM25 score of every doc containing at least one of ``terms`` (deduplicated here too)."""
    n = index.N
    avgdl = index.avgdl
    scores: dict[int, float] = {}
    if n == 0:
        return scores
    for term in dict.fromkeys(terms):
        postings = index.postings.get(term)
        if not postings:
            continue
        weight = idf(n, len(postings))
        for doc_id, tf in postings:
            length = index.docs[doc_id].length
            norm = 1.0 - b + b * (length / avgdl if avgdl > 0 else 0.0)
            scores[doc_id] = scores.get(doc_id, 0.0) + weight * tf * (k1 + 1) / (tf + k1 * norm)
    return scores


def make_snippet(
    text: str, terms: list[str] | set[str], window: int = DEFAULT_WINDOW
) -> tuple[str, list[tuple[int, int]]]:
    """Best ``window``-word passage of ``text`` for ``terms`` and the match spans in it."""
    wanted = set(terms)
    words = tokenize_with_offsets(text, stopwords=False, min_length=1)
    if not words or window <= 0:
        return "", []
    window = min(window, len(words))
    matches = [i for i, (t, _, _) in enumerate(words) if t in wanted]

    best_start = 0
    if matches:
        best_key = (-1, -1)
        counts: dict[str, int] = {}
        lo = 0  # index into matches of the first match inside the window
        hi = 0  # index into matches of the first match after the window
        # Candidate windows start at each match (the densest window can always be shifted so
        # that it starts on a match without losing any), clamped to the end of the text.
        for m in matches:
            start = min(m, len(words) - window)
            end = start + window
            while hi < len(matches) and matches[hi] < end:
                term = words[matches[hi]][0]
                counts[term] = counts.get(term, 0) + 1
                hi += 1
            while lo < hi and matches[lo] < start:
                term = words[matches[lo]][0]
                counts[term] -= 1
                if counts[term] == 0:
                    del counts[term]
                lo += 1
            key = (len(counts), hi - lo)
            if key > best_key:
                best_key, best_start = key, start
    first, last = best_start, best_start + window - 1

    seg_start, seg_end = words[first][1], words[last][2]
    # Keep punctuation glued to the edge words ("(Call", "whale."), never a further word.
    while seg_start > 0 and _is_punct(text[seg_start - 1]):
        seg_start -= 1
    while seg_end < len(text) and _is_punct(text[seg_end]):
        seg_end += 1
    prefix = ELLIPSIS + " " if text[:seg_start].strip() else ""
    suffix = " " + ELLIPSIS if text[seg_end:].strip() else ""

    # Collapse whitespace while tracking where each original offset lands.
    pieces: list[str] = [prefix]
    out_len = len(prefix)
    offset_map: dict[int, int] = {}
    pos = seg_start
    targets = sorted({o for i in range(first, last + 1) for o in words[i][1:]})
    ti = 0
    for ws in _WS_RE.finditer(text, seg_start, seg_end):
        chunk = text[pos:ws.start()]
        while ti < len(targets) and targets[ti] <= ws.start():
            offset_map[targets[ti]] = out_len + targets[ti] - pos
            ti += 1
        pieces.append(chunk + " ")
        out_len += len(chunk) + 1
        pos = ws.end()
    while ti < len(targets):
        offset_map[targets[ti]] = out_len + targets[ti] - pos
        ti += 1
    pieces.append(text[pos:seg_end])
    pieces.append(suffix)
    snippet = "".join(pieces)
    spans = [
        (offset_map[words[i][1]], offset_map[words[i][2]])
        for i in range(first, last + 1)
        if words[i][0] in wanted
    ]
    return snippet, spans


def _is_punct(char: str) -> bool:
    return not char.isspace() and not char.isalnum()


def _read_source(path: str) -> str | None:
    try:
        data = Path(path).read_bytes()
    except OSError:
        return None
    return strip_boilerplate(decode(data))


def search(
    index: Index,
    query: str,
    k: int = 10,
    *,
    k1: float = DEFAULT_K1,
    b: float = DEFAULT_B,
    snippets: bool = True,
    window: int = DEFAULT_WINDOW,
) -> list[Hit]:
    """Top ``k`` BM25 hits for ``query`` with snippets (see module docstring)."""
    terms = query_terms(query)
    if not terms or k <= 0:
        return []
    scores = bm25_scores(index, terms, k1, b)
    ranked = sorted(scores.items(), key=lambda item: (-item[1], item[0]))[:k]
    hits: list[Hit] = []
    for doc_id, score in ranked:
        doc = index.docs[doc_id]
        snippet, spans = "", list[tuple[int, int]]()
        if snippets:
            text = _read_source(doc.path)
            if text is not None:
                snippet, spans = make_snippet(text, terms, window)
        hits.append(Hit(doc_id, doc.id, doc.title, doc.author, score, snippet, spans))
    return hits
