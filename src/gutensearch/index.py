"""``index`` subcommand: in-memory inverted index, saved to and loaded from disk.

Building
--------
:func:`build_index` reads the catalog CSV with :func:`gutensearch.download.read_catalog`
(columns ``id``, ``title``, ``author``; extra columns ignored; ids must be unique integers, else
``ValueError``) and, for every catalog row whose text file ``<raw_dir>/<id>.txt`` exists, reads
the file (UTF-8, BOM tolerated, latin-1 fallback), keeps the
body between the Gutenberg START/END markers when they are present (files written by
``download`` already have them stripped) and tokenises it with :mod:`gutensearch.tokenizer`
using its defaults (decision D-001). Rows without a file are skipped (``Index.skipped``
during the build, not saved).

Internal doc ids are dense integers ``0..N-1`` in catalog order; ``Index.docs[d]`` holds the
Gutenberg id, title, author, source path and length (number of indexed tokens). The source
path is stored resolved and absolute, as it was at build time: the index is not portable across
machines or checkouts and must be rebuilt if ``raw_dir`` moves (orchestrator decision).
``Index.postings[term]`` is a list of ``(doc_id, term_frequency)`` sorted by doc id.
``avgdl`` is the mean doc length (0.0 for an empty index).

On-disk format (``FORMAT_VERSION`` = 1)
--------------------------------------
One gzip-compressed UTF-8 JSON file, by default ``<dir>/index.json.gz``::

    {
      "format": "gutensearch-index",
      "version": 1,
      "N": <int>, "avgdl": <float>,
      "docs": [{"id": <int>, "title": str, "author": str, "path": str, "length": <int>}, ...],
      "postings": {"<term>": [doc0, tf0, doc1, tf1, ...], ...}   # flat pairs, terms sorted
    }

:meth:`Index.load` raises :class:`IndexFormatError` on a wrong ``format`` marker, a version
other than the integer ``FORMAT_VERSION`` (``True`` or ``1.0`` are rejected), and on a
structurally corrupt file (``"corrupt index: ..."``): ``N`` not an integer equal to the number of
docs, missing or mistyped fields, odd-length posting lists, posting doc ids outside ``0..N-1``.
:meth:`Index.save` and :meth:`Index.load` accept a file path or a directory (then
``<dir>/index.json.gz`` is used); a path that does not exist and does not end in ``.gz`` is
treated as a directory. Saving is atomic (temp file + rename).

CLI: ``python -m gutensearch index [--raw data/raw] [--catalog data/catalog.csv]
[--out data/index]``.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import sys
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from gutensearch.download import decode, read_catalog, strip_boilerplate
from gutensearch.tokenizer import tokenize

__all__ = [
    "FORMAT_NAME",
    "FORMAT_VERSION",
    "INDEX_FILENAME",
    "Doc",
    "Index",
    "IndexFormatError",
    "add_arguments",
    "build_index",
    "index_file",
    "run",
]

FORMAT_NAME = "gutensearch-index"
FORMAT_VERSION = 1
INDEX_FILENAME = "index.json.gz"

DEFAULT_RAW = Path("data/raw")
DEFAULT_CATALOG = Path("data/catalog.csv")
DEFAULT_OUT = Path("data/index")


class IndexFormatError(ValueError):
    """The file is not a gutensearch index of the supported format version."""


@dataclass(frozen=True)
class Doc:
    """Metadata of one indexed book."""

    id: int
    title: str
    author: str
    path: str
    length: int


@dataclass
class Index:
    """Inverted index: term -> [(doc_id, tf), ...] sorted by doc id, plus doc metadata."""

    docs: list[Doc] = field(default_factory=list)
    postings: dict[str, list[tuple[int, int]]] = field(default_factory=dict)
    skipped: list[int] = field(default_factory=list, compare=False)

    @property
    def N(self) -> int:  # noqa: N802 - BM25 notation
        return len(self.docs)

    @property
    def avgdl(self) -> float:
        return sum(d.length for d in self.docs) / len(self.docs) if self.docs else 0.0

    def add(self, book_id: int, title: str, author: str, path: str, terms: list[str]) -> int:
        """Append one document and its terms; return its internal doc id."""
        doc_id = len(self.docs)
        self.docs.append(Doc(book_id, title, author, path, len(terms)))
        for term, tf in sorted(Counter(terms).items()):
            self.postings.setdefault(term, []).append((doc_id, tf))
        return doc_id

    def to_json(self) -> dict[str, Any]:
        return {
            "format": FORMAT_NAME,
            "version": FORMAT_VERSION,
            "N": self.N,
            "avgdl": self.avgdl,
            "docs": [
                {"id": d.id, "title": d.title, "author": d.author, "path": d.path,
                 "length": d.length}
                for d in self.docs
            ],
            "postings": {
                term: [x for pair in self.postings[term] for x in pair]
                for term in sorted(self.postings)
            },
        }

    @classmethod
    def from_json(cls, data: Any) -> Index:
        if not isinstance(data, dict) or data.get("format") != FORMAT_NAME:
            raise IndexFormatError("not a gutensearch index (missing 'format' marker)")
        version = data.get("version")
        if type(version) is not int or version != FORMAT_VERSION:
            raise IndexFormatError(
                f"unsupported index format version {version!r} (expected {FORMAT_VERSION}); "
                "rebuild it with `python -m gutensearch index`"
            )
        try:
            return cls._from_json_body(data)
        except IndexFormatError:
            raise
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise IndexFormatError(f"corrupt index: {type(exc).__name__}: {exc}") from exc

    @classmethod
    def _from_json_body(cls, data: dict[str, Any]) -> Index:
        docs = [
            Doc(_int(d["id"]), _str(d["title"]), _str(d["author"]), _str(d["path"]),
                _int(d["length"]))
            for d in data["docs"]
        ]
        n = data.get("N")
        if type(n) is not int or n != len(docs):
            raise IndexFormatError(f"corrupt index: N={n!r} but {len(docs)} docs")
        postings: dict[str, list[tuple[int, int]]] = {}
        for term, flat in data["postings"].items():
            if not isinstance(flat, list):
                raise TypeError(f"postings of {term!r} is not a list")
            pairs = list(zip(flat[0::2], flat[1::2], strict=True))
            for doc_id, tf in pairs:
                if type(doc_id) is not int or not 0 <= doc_id < n:
                    raise IndexFormatError(
                        f"corrupt index: posting doc id {doc_id!r} of {term!r} not in 0..{n - 1}"
                    )
                _int(tf)
            postings[str(term)] = pairs
        return cls(docs=docs, postings=postings)

    def save(self, path: str | os.PathLike[str]) -> Path:
        """Write the index (gzip JSON, atomically); return the file written."""
        target = index_file(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".tmp")
        payload = json.dumps(self.to_json(), ensure_ascii=False, separators=(",", ":"))
        with gzip.open(tmp, "wt", encoding="utf-8") as fh:
            fh.write(payload)
        os.replace(tmp, target)
        return target

    @classmethod
    def load(cls, path: str | os.PathLike[str]) -> Index:
        """Read an index written by :meth:`save`; raise IndexFormatError if unsupported."""
        target = index_file(path)
        try:
            with gzip.open(target, "rt", encoding="utf-8") as fh:
                data = json.load(fh)
        except (gzip.BadGzipFile, json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise IndexFormatError(f"{target}: not a gutensearch index ({exc})") from exc
        return cls.from_json(data)


def _int(value: Any) -> int:
    if type(value) is not int:
        raise TypeError(f"expected an integer, got {value!r}")
    return value


def _str(value: Any) -> str:
    if not isinstance(value, str):
        raise TypeError(f"expected a string, got {value!r}")
    return value


def index_file(path: str | os.PathLike[str]) -> Path:
    """Resolve a file-or-directory argument to the index file path."""
    p = Path(path)
    if p.is_dir() or (not p.exists() and not p.name.endswith(".gz")):
        return p / INDEX_FILENAME
    return p


def build_index(raw_dir: str | os.PathLike[str], catalog_path: str | os.PathLike[str]) -> Index:
    """Index every catalog book whose text file exists in ``raw_dir``."""
    raw = Path(raw_dir)
    index = Index()
    for book in read_catalog(Path(catalog_path)):
        source = raw / f"{book.id}.txt"
        if not source.is_file():
            index.skipped.append(book.id)
            continue
        body = strip_boilerplate(decode(source.read_bytes()))
        index.add(book.id, book.title, book.author, str(source.resolve()), tokenize(body))
    return index


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--raw", type=Path, default=DEFAULT_RAW,
                        help=f"directory of <id>.txt books (default: {DEFAULT_RAW})")
    parser.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG,
                        help=f"id,title,author CSV (default: {DEFAULT_CATALOG})")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT,
                        help=f"output directory or .gz file (default: {DEFAULT_OUT})")


def run(args: argparse.Namespace) -> int:
    if not args.catalog.is_file():
        print(f"index: catalog not found: {args.catalog}", file=sys.stderr)
        return 1
    if not args.raw.is_dir():
        print(f"index: raw directory not found: {args.raw}", file=sys.stderr)
        return 1
    try:
        index = build_index(args.raw, args.catalog)
    except (KeyError, ValueError) as exc:
        detail = f"missing column {exc}" if isinstance(exc, KeyError) else str(exc)
        print(f"index: bad catalog {args.catalog}: {detail}", file=sys.stderr)
        return 1
    if index.N == 0:
        print(f"index: no book of {args.catalog} found in {args.raw}", file=sys.stderr)
        return 1
    target = index.save(args.out)
    print(
        f"indexed {index.N} books ({len(index.postings)} terms, avgdl {index.avgdl:.1f}), "
        f"{len(index.skipped)} missing; wrote {target}"
    )
    return 0
