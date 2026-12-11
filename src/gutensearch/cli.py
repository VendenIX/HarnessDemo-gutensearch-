"""``search`` subcommand and console script: top BM25 hits with highlighted snippets.

Usage: ``search <query...> [--index data/index] [-k 10] [--color auto|always|never]`` or
``python -m gutensearch search ...`` (same options; registry key ``search`` -> this module).

Loads the index written by ``python -m gutensearch index`` (a directory or a ``.gz`` file,
default ``data/index/``), ranks with :func:`gutensearch.ranking.search` and prints, per hit::

     1. 12.3456  Moby Dick; Or, The Whale - Herman Melville
         … the [whale] rose from the sea …

Query-term matches in the snippet are wrapped in ANSI bold (``\\x1b[1m`` ... ``\\x1b[0m``) when
colour is on, in ``[brackets]`` otherwise. ``--color auto`` (default) means colour only when
stdout is a TTY. Exit codes: 0 with results, 0 with ``no results`` (printed to stdout) when
nothing matches, 1 when the index is missing or unreadable (message on stderr).
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TextIO

from gutensearch.index import Index, IndexFormatError, index_file
from gutensearch.ranking import Hit, search

__all__ = [
    "BOLD",
    "DEFAULT_INDEX",
    "DEFAULT_K",
    "RESET",
    "add_arguments",
    "format_hit",
    "highlight",
    "main",
    "run",
]

DEFAULT_INDEX = Path("data/index")
DEFAULT_K = 10
BOLD = "\x1b[1m"
RESET = "\x1b[0m"


def highlight(snippet: str, spans: Sequence[tuple[int, int]], color: bool) -> str:
    """Wrap each ``snippet[start:end]`` span in ANSI bold (``color``) or ``[brackets]``."""
    left, right = (BOLD, RESET) if color else ("[", "]")
    pieces: list[str] = []
    pos = 0
    for start, end in sorted(spans):
        if start < pos or end <= start:
            continue  # spans are sorted and disjoint by contract; ignore anything else
        pieces += [snippet[pos:start], left, snippet[start:end], right]
        pos = end
    pieces.append(snippet[pos:])
    return "".join(pieces)


def format_hit(rank: int, hit: Hit, color: bool) -> str:
    """Two lines: rank, score, title and author, then the highlighted snippet (if any)."""
    title = f"{BOLD}{hit.title}{RESET}" if color else hit.title
    byline = f" - {hit.author}" if hit.author else ""
    lines = [f"{rank:2d}. {hit.score:8.4f}  {title}{byline}"]
    if hit.snippet:
        lines.append(f"    {highlight(hit.snippet, hit.spans, color)}")
    return "\n".join(lines)


def _use_color(mode: str, stream: TextIO) -> bool:
    if mode == "always":
        return True
    if mode == "never":
        return False
    isatty = getattr(stream, "isatty", None)
    return bool(isatty and isatty())


def _positive_int(value: str) -> int:
    n = int(value)
    if n <= 0:
        raise argparse.ArgumentTypeError(f"must be a positive integer, got {value}")
    return n


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("query", nargs="+", help="free-text query (several words allowed)")
    parser.add_argument("--index", type=Path, default=DEFAULT_INDEX,
                        help=f"index directory or .gz file (default: {DEFAULT_INDEX})")
    parser.add_argument("-k", "--top", dest="k", type=_positive_int, default=DEFAULT_K,
                        help=f"number of results (default: {DEFAULT_K})")
    parser.add_argument("--color", choices=("auto", "always", "never"), default="auto",
                        help="highlight matches in ANSI bold (default: auto, only on a TTY)")


def run(args: argparse.Namespace) -> int:
    target = index_file(args.index)
    if not target.is_file():
        print(
            f"search: no index found at {target}; build it with `python -m gutensearch index`",
            file=sys.stderr,
        )
        return 1
    try:
        index = Index.load(target)
    except (IndexFormatError, OSError) as exc:
        print(f"search: cannot load index {target}: {exc}", file=sys.stderr)
        return 1
    query = " ".join(args.query)
    hits = search(index, query, k=args.k)
    out = sys.stdout
    if not hits:
        print(f"no results for {query!r}", file=out)
        return 0
    color = _use_color(args.color, out)
    for rank, hit in enumerate(hits, start=1):
        print(format_hit(rank, hit, color), file=out)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point of the ``search`` console script."""
    parser = argparse.ArgumentParser(
        prog="search", description="Search the Gutenberg index (BM25) and print the top hits."
    )
    add_arguments(parser)
    args = parser.parse_args(list(sys.argv[1:] if argv is None else argv))
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
