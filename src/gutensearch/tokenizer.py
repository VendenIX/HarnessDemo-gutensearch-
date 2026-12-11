"""Deterministic tokenizer shared by indexing, queries and snippet highlighting.

Pipeline
--------
1. Split the ORIGINAL text with a regex into word spans: runs of letters/digits
   (underscore excluded), combining marks allowed inside a word (so decomposed
   "Cafe\\u0301" stays one word), and inner apostrophes (``'`` or ``’``)
   joining two runs ("don't", "o'clock"). Leading/trailing apostrophes are not
   part of a word.
2. A trailing possessive ``'s`` is cut off the span ("John's" -> "john", span
   covers "John").
3. Each span is normalised by :func:`normalize`: casefold, NFKD, drop combining
   marks, drop every remaining non-alphanumeric character (apostrophes,
   fraction slash, ...). "Café" -> "cafe", "Straße" -> "strasse",
   "ﬁne" -> "fine", "don't" -> "dont".
4. Terms shorter than ``min_length`` (counted on the normalised term) and,
   when ``stopwords`` is true, terms in :data:`STOPWORDS` are dropped.

Offsets are ``(start, end)`` into the original text, and the invariant
``normalize(text[start:end]) == term`` holds for every returned triple, even
when normalisation changes the length (ligatures, "ß", decomposed accents).
"""

from __future__ import annotations

import re
import unicodedata

__all__ = [
    "DEFAULT_MIN_LENGTH",
    "STOPWORDS",
    "normalize",
    "tokenize",
    "tokenize_with_offsets",
]

DEFAULT_MIN_LENGTH = 2

# Small English stopword list, already in normalised form (no apostrophes).
_STOPWORDS_TEXT = """
    a about above after again against all am an and any are as at be because been
    before being below between both but by can could did do does doing down during
    each few for from further had has have having he her here hers herself him
    himself his how i if in into is it its itself just me more most my myself no nor
    not now of off on once only or other our ours ourselves out over own same she
    should so some such than that the their theirs them themselves then there these
    they this those through to too under until up very was we were what when where
    which while who whom why will with would you your yours yourself yourselves
    dont doesnt didnt isnt wasnt arent werent cant couldnt wouldnt shouldnt wont
    im ive id ill youre youve youll theyre theyve weve hes shes thats theres
    upon shall unto thee thou thy thine hath doth ye
"""
STOPWORDS: frozenset[str] = frozenset(_STOPWORDS_TEXT.split())

_MARKS = "\u0300-\u036f\u1ab0-\u1aff\u1dc0-\u1dff\u20d0-\u20ff\ufe20-\ufe2f"
_RUN = rf"[^\W_](?:[^\W_]|[{_MARKS}])*"
_WORD_RE = re.compile(rf"{_RUN}(?:['\u2019]{_RUN})*")
_POSSESSIVE_RE = re.compile(r"['\u2019][sS]$")


def normalize(word: str) -> str:
    """Return the normalised form of a word (see module docstring, step 3)."""
    folded = unicodedata.normalize("NFKD", word.casefold())
    return "".join(c for c in folded if c.isalnum() and not unicodedata.combining(c))


def tokenize_with_offsets(
    text: str,
    *,
    stopwords: bool = True,
    min_length: int = DEFAULT_MIN_LENGTH,
) -> list[tuple[str, int, int]]:
    """Return ``(term, start, end)`` triples, offsets into the original ``text``."""
    out: list[tuple[str, int, int]] = []
    for match in _WORD_RE.finditer(text):
        start, end = match.span()
        possessive = _POSSESSIVE_RE.search(match.group())
        if possessive is not None and possessive.start() > 0:
            end = start + possessive.start()
        term = normalize(text[start:end])
        if len(term) < min_length or not term:
            continue
        if stopwords and term in STOPWORDS:
            continue
        out.append((term, start, end))
    return out


def tokenize(
    text: str,
    *,
    stopwords: bool = True,
    min_length: int = DEFAULT_MIN_LENGTH,
) -> list[str]:
    """Return the normalised terms of ``text`` (same filtering as the offsets API)."""
    triples = tokenize_with_offsets(text, stopwords=stopwords, min_length=min_length)
    return [t for t, _, _ in triples]
