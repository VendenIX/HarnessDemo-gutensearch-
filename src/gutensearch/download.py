"""``download`` subcommand: polite fetcher of Project Gutenberg plain texts.

For every book of the catalog (``id,title,author`` CSV), fetch
``https://www.gutenberg.org/cache/epub/<id>/pg<id>.txt`` with urllib, keep only the text
between the ``*** START OF ... ***`` and ``*** END OF ... ***`` markers and write it to
``<out>/<id>.txt``. A run is resumable: books whose file already exists are skipped.

Politeness rules:

- at least 2 s between two consecutive requests (``--delay``, values below 2 s are refused);
- a generic User-Agent, without personal data;
- retries with exponential backoff on 5xx responses only;
- a 403, a 429 or an HTML page (block or captcha page) stops the whole run at once with a
  non-zero exit status (``BLOCKED_EXIT``) and a clear message: no retry, no workaround.

A 404 or any other client error is recorded as a failure in ``<out>/manifest.json`` and the
run continues.
"""

from __future__ import annotations

import argparse
import csv
import http.client
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

URL_TEMPLATE = "https://www.gutenberg.org/cache/epub/{id}/pg{id}.txt"
USER_AGENT = "gutensearch/0.1 (stdlib mini search engine; polite bulk download)"
MIN_DELAY = 2.0
DEFAULT_RETRIES = 3
DEFAULT_TIMEOUT = 60.0
BLOCKED_EXIT = 3
MANIFEST_NAME = "manifest.json"
BLOCK_CODES = frozenset({403, 429})

# Only the Gutenberg markers ("*** START OF THE/THIS PROJECT GUTENBERG EBOOK ... ***"), never
# an in-book line such as "*** End of chapter one ***".
_MARKER = (
    r"^\*\*\*[ \t]*{kind}[ \t]+OF[ \t]+(?:THE|THIS)[ \t]+PROJECT[ \t]+GUTENBERG\b"
    r"[^\n]*?\*\*\*[ \t]*\r?$"
)
_START_RE = re.compile(_MARKER.format(kind="START"), re.IGNORECASE | re.MULTILINE)
_END_RE = re.compile(_MARKER.format(kind="END"), re.IGNORECASE | re.MULTILINE)


class BlockedError(RuntimeError):
    """The server refused us (403/429 or HTML block page): the run must stop."""


class FetchError(RuntimeError):
    """A per-book failure (404, other 4xx, 5xx after retries, network error)."""


@dataclass(frozen=True)
class Book:
    id: int
    title: str
    author: str


def delay_arg(value: str) -> float:
    """argparse type for ``--delay``: a number of seconds, never below ``MIN_DELAY``."""
    try:
        delay = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid delay: {value!r}") from exc
    if not delay >= MIN_DELAY:  # also rejects NaN
        raise argparse.ArgumentTypeError(
            f"delay must be at least {MIN_DELAY:g} s (got {value}): be polite to Gutenberg"
        )
    return delay


def read_catalog(path: Path) -> list[Book]:
    """Read the ``id,title,author`` catalog; ids must be unique integers."""
    books: list[Book] = []
    seen: set[int] = set()
    with path.open(newline="", encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            book_id = int(row["id"])
            if book_id in seen:
                raise ValueError(f"duplicate id {book_id} in {path}")
            seen.add(book_id)
            books.append(Book(book_id, row["title"].strip(), row["author"].strip()))
    return books


def decode(data: bytes) -> str:
    """Decode as UTF-8 (BOM tolerated), falling back to latin-1."""
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("latin-1")


def strip_boilerplate(text: str) -> str:
    """Keep only the body between the Gutenberg START and END marker lines.

    A missing START marker keeps the text from the beginning, a missing END marker keeps it
    to the end.
    """
    start = _START_RE.search(text)
    begin = start.end() if start else 0
    end = _END_RE.search(text, begin)
    finish = end.start() if end else len(text)
    return text[begin:finish].strip() + "\n"


def looks_like_html(data: bytes, content_type: str | None) -> bool:
    """True for an HTML page (block, captcha or error page) instead of plain text."""
    if content_type is not None and "html" in content_type.lower():
        return True
    head = data[:1024].removeprefix(b"\xef\xbb\xbf").lstrip().lower()
    return head.startswith((b"<!doctype html", b"<html", b"<head", b"<title"))


class Fetcher:
    """Issues requests with at least ``delay`` seconds between two consecutive ones."""

    def __init__(self, delay: float, retries: int, timeout: float) -> None:
        if not delay >= MIN_DELAY:
            raise ValueError(f"delay must be at least {MIN_DELAY:g} s")
        self.delay = delay
        self.retries = retries
        self.timeout = timeout
        self.requests = 0

    def _wait(self, seconds: float) -> None:
        if self.requests > 0:
            time.sleep(seconds)

    def _request(self, url: str, wait: float) -> tuple[bytes, str | None]:
        self._wait(wait)
        self.requests += 1
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            data: bytes = resp.read()
            content_type: str | None = resp.headers.get("Content-Type")
        return data, content_type

    def fetch(self, url: str) -> bytes:
        """Return the body of ``url``; raise BlockedError or FetchError."""
        wait = self.delay
        for attempt in range(self.retries + 1):
            try:
                data, content_type = self._request(url, wait)
            except urllib.error.HTTPError as exc:
                if exc.code in BLOCK_CODES:
                    raise BlockedError(f"HTTP {exc.code} on {url}") from exc
                if 500 <= exc.code < 600 and attempt < self.retries:
                    wait = self.delay * 2 ** (attempt + 1)
                    continue
                raise FetchError(f"HTTP {exc.code}") from exc
            except http.client.HTTPException as exc:  # e.g. IncompleteRead: transient
                if attempt < self.retries:
                    wait = self.delay * 2 ** (attempt + 1)
                    continue
                raise FetchError(f"protocol error: {type(exc).__name__}: {exc}") from exc
            except urllib.error.URLError as exc:
                raise FetchError(f"network error: {exc.reason}") from exc
            except OSError as exc:  # timeouts, connection resets
                raise FetchError(f"network error: {exc}") from exc
            if looks_like_html(data, content_type):
                raise BlockedError(f"HTML page instead of plain text on {url}")
            return data
        raise AssertionError("unreachable")  # pragma: no cover


def _write_atomic(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".part")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _load_manifest(path: Path, log: Any) -> dict[str, Any] | None:
    """The previous manifest, or None if absent or unreadable."""
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        print(f"download: ignoring unreadable {path}: {exc}", file=log)
        return None
    return data if isinstance(data, dict) else None


def _previous_entries(previous: dict[str, Any] | None, key: str, done: set[int]) -> list[Any]:
    """Entries of ``previous[key]`` whose id was not processed in this run."""
    if previous is None or not isinstance(previous.get(key), list):
        return []
    return [e for e in previous[key] if isinstance(e, dict) and e.get("id") not in done]


def download_all(
    books: list[Book], out_dir: Path, fetcher: Fetcher, *, log: Any = sys.stderr
) -> tuple[dict[str, Any], bool]:
    """Download ``books`` into ``out_dir``; return (manifest, blocked).

    The manifest is merged with an existing one: entries of books not processed in this run
    (``--limit``, a run stopped by a block) are kept, entries of processed books are replaced.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    previous = _load_manifest(out_dir / MANIFEST_NAME, log)
    processed: set[int] = set()
    successes: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    blocked = False
    block_reason = ""
    for book in books:
        path = out_dir / f"{book.id}.txt"
        processed.add(book.id)
        entry: dict[str, Any] = {"id": book.id, "title": book.title, "author": book.author}
        if path.exists():
            successes.append({**entry, "file": path.name, "skipped": True})
            continue
        url = URL_TEMPLATE.format(id=book.id)
        try:
            data = fetcher.fetch(url)
        except BlockedError as exc:
            blocked = True
            block_reason = str(exc)
            failures.append({**entry, "reason": f"blocked: {exc}"})
            break
        except FetchError as exc:
            failures.append({**entry, "reason": str(exc)})
            print(f"download: {book.id} failed: {exc}", file=log)
            continue
        _write_atomic(path, strip_boilerplate(decode(data)))
        successes.append({**entry, "file": path.name, "skipped": False})
        print(f"download: {book.id} ok", file=log)
    manifest: dict[str, Any] = {
        "source": URL_TEMPLATE,
        "requests": fetcher.requests,
        "blocked": block_reason or None,
        "successes": _previous_entries(previous, "successes", processed) + successes,
        "failures": _previous_entries(previous, "failures", processed) + failures,
    }
    _write_atomic(
        out_dir / MANIFEST_NAME, json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
    )
    return manifest, blocked


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--catalog", type=Path, default=Path("data/catalog.csv"), help="id,title,author CSV"
    )
    parser.add_argument(
        "--out", type=Path, default=Path("data/raw"), help="output directory for <id>.txt"
    )
    parser.add_argument(
        "--delay",
        type=delay_arg,
        default=MIN_DELAY,
        help=f"seconds between requests (minimum {MIN_DELAY:g})",
    )
    parser.add_argument(
        "--retries", type=int, default=DEFAULT_RETRIES, help="retries on 5xx responses"
    )
    parser.add_argument(
        "--timeout", type=float, default=DEFAULT_TIMEOUT, help="per-request timeout (s)"
    )
    parser.add_argument("--limit", type=int, default=None, help="only the first N books")


def run(args: argparse.Namespace) -> int:
    books = read_catalog(args.catalog)
    if args.limit is not None:
        books = books[: args.limit]
    fetcher = Fetcher(args.delay, max(0, args.retries), args.timeout)
    manifest, blocked = download_all(books, args.out, fetcher)
    if blocked:
        print(
            f"download: STOPPED, the server is refusing requests ({manifest['blocked']}). "
            "Not retrying; wait and rerun later (already downloaded files are kept).",
            file=sys.stderr,
        )
        return BLOCKED_EXIT
    print(
        f"download: {len(manifest['successes'])} present, {len(manifest['failures'])} failed; "
        f"manifest at {args.out / MANIFEST_NAME}",
        file=sys.stderr,
    )
    return 0
