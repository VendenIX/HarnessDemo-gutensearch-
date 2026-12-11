"""Tests of the ``download`` subcommand: urlopen and time.sleep are mocked, no network."""

from __future__ import annotations

import argparse
import csv
import email.message
import http.client
import io
import json
import socket
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from gutensearch import download
from gutensearch.__main__ import main

CATALOG = Path(__file__).resolve().parent.parent / "data" / "catalog.csv"

BODY = "It is a truth universally acknowledged.\nCafé au lait.\n"
GUTENBERG_TEXT = (
    "﻿The Project Gutenberg eBook of Test\n\nThis eBook is for the use of anyone.\n\n"
    "*** START OF THE PROJECT GUTENBERG EBOOK TEST ***\n\n"
    + BODY
    + "\n*** END OF THE PROJECT GUTENBERG EBOOK TEST ***\n\nLicense text, not to be indexed.\n"
)


class FakeResponse(io.BytesIO):
    def __init__(self, data: bytes, content_type: str = "text/plain; charset=utf-8") -> None:
        super().__init__(data)
        self.headers = email.message.Message()
        self.headers["Content-Type"] = content_type


def http_error(url: str, code: int) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(url, code, f"HTTP {code}", email.message.Message(), None)


class BrokenResponse(FakeResponse):
    """A response whose body read fails (e.g. the connection drops mid-transfer)."""

    def __init__(self, exc: Exception) -> None:
        super().__init__(b"")
        self.exc = exc

    def read(self, size: int | None = -1) -> bytes:
        raise self.exc


Reply = int | bytes | tuple[bytes, str] | Exception


class FakeNet:
    """Replays scripted replies per book id and records every request and sleep."""

    def __init__(self, replies: dict[int, list[Reply]]) -> None:
        self.replies = replies
        self.events: list[tuple[str, Any]] = []
        self.user_agents: list[str | None] = []

    def urlopen(self, req: urllib.request.Request, timeout: float | None = None) -> FakeResponse:
        url = req.full_url
        self.events.append(("get", url))
        self.user_agents.append(req.get_header("User-agent"))
        book_id = int(url.rsplit("/pg", 1)[1].removesuffix(".txt"))
        reply = self.replies[book_id].pop(0)
        if isinstance(reply, int):
            raise http_error(url, reply)
        if isinstance(reply, Exception):
            return BrokenResponse(reply)
        if isinstance(reply, tuple):
            return FakeResponse(*reply)
        return FakeResponse(reply)

    def sleep(self, seconds: float) -> None:
        self.events.append(("sleep", seconds))

    @property
    def gets(self) -> list[str]:
        return [str(arg) for kind, arg in self.events if kind == "get"]


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Any real connection attempt fails the test."""

    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("real network access attempted in a test")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(urllib.request, "urlopen", refuse)


@pytest.fixture
def fake_net(monkeypatch: pytest.MonkeyPatch) -> Iterator[Callable[..., FakeNet]]:
    def install(replies: dict[int, list[Reply]]) -> FakeNet:
        net = FakeNet(replies)
        monkeypatch.setattr(urllib.request, "urlopen", net.urlopen)
        monkeypatch.setattr(download.time, "sleep", net.sleep)
        return net

    yield install


def write_catalog(path: Path, ids: list[int]) -> Path:
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "title", "author"])
        for i in ids:
            w.writerow([i, f"Book {i}", f"Author {i}"])
    return path


def run_cli(tmp_path: Path, ids: list[int], *extra: str) -> int:
    catalog = write_catalog(tmp_path / "catalog.csv", ids)
    out = tmp_path / "raw"
    return main(["download", "--catalog", str(catalog), "--out", str(out), *extra])


def manifest(tmp_path: Path) -> dict[str, Any]:
    data: dict[str, Any] = json.loads((tmp_path / "raw" / "manifest.json").read_text("utf-8"))
    return data


# --- catalog ---------------------------------------------------------------------------------


def test_catalog_has_300_unique_rows() -> None:
    with CATALOG.open(newline="", encoding="utf-8") as fh:
        reader = csv.DictReader(fh)
        assert reader.fieldnames == ["id", "title", "author"]
        rows = list(reader)
    assert len(rows) >= 300
    ids = [int(r["id"]) for r in rows]
    assert all(i > 0 for i in ids)
    assert len(set(ids)) == len(ids)
    assert all(r["title"].strip() and r["author"].strip() for r in rows)
    assert len(download.read_catalog(CATALOG)) == len(rows)


def test_read_catalog_rejects_duplicate_ids(tmp_path: Path) -> None:
    path = write_catalog(tmp_path / "c.csv", [1, 2, 1])
    with pytest.raises(ValueError, match="duplicate"):
        download.read_catalog(path)


# --- text processing -------------------------------------------------------------------------


def test_strip_boilerplate_keeps_only_body() -> None:
    out = download.strip_boilerplate(GUTENBERG_TEXT)
    assert out == BODY
    assert "Project Gutenberg" not in out and "License" not in out


def test_strip_boilerplate_on_fixture_books(book_paths: dict[str, Path]) -> None:
    for path in book_paths.values():
        out = download.strip_boilerplate(path.read_text(encoding="utf-8"))
        assert "*** START" not in out and "*** END" not in out
        assert "license" not in out.lower()
        assert out.strip()


def test_strip_boilerplate_crlf_and_missing_markers() -> None:
    crlf = GUTENBERG_TEXT.replace("\n", "\r\n")
    assert download.strip_boilerplate(crlf).replace("\r\n", "\n") == BODY
    assert download.strip_boilerplate("no markers here\n") == "no markers here\n"


def test_strip_boilerplate_ignores_in_book_star_lines() -> None:
    text = (
        "*** START OF THE PROJECT GUTENBERG EBOOK X ***\nA\n*** End of chapter one ***\n"
        "*** start of chapter two ***\nB\n*** END OF THE PROJECT GUTENBERG EBOOK X ***\nlicense\n"
    )
    assert download.strip_boilerplate(text) == (
        "A\n*** End of chapter one ***\n*** start of chapter two ***\nB\n"
    )
    # older "THIS" variant, odd spacing and case
    old = "header\n***START OF THIS PROJECT GUTENBERG EBOOK X***\nbody\n"
    old += "*** end of this project  gutenberg ebook x ***\nfooter\n"
    assert download.strip_boilerplate(old) == "body\n"


def test_decode_utf8_then_latin1() -> None:
    assert download.decode("Café".encode()) == "Café"
    assert download.decode("﻿Café".encode()) == "Café"
    assert download.decode("Café".encode("latin-1")) == "Café"


def test_delay_below_two_seconds_refused() -> None:
    assert download.delay_arg("2") == 2.0
    assert download.delay_arg("3.5") == 3.5
    for bad in ["1.99", "0", "-1", "nan", "abc"]:
        with pytest.raises(argparse.ArgumentTypeError):
            download.delay_arg(bad)
    with pytest.raises(ValueError):
        download.Fetcher(1.0, 0, 1.0)


def test_cli_refuses_small_delay(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        run_cli(tmp_path, [1], "--delay", "0.5")
    assert exc.value.code != 0
    assert "at least 2" in capsys.readouterr().err


# --- downloader ------------------------------------------------------------------------------


def test_downloads_strip_and_delay_between_requests(
    tmp_path: Path, fake_net: Callable[..., FakeNet]
) -> None:
    net = fake_net({1: [GUTENBERG_TEXT.encode()], 2: [GUTENBERG_TEXT.encode()]})
    assert run_cli(tmp_path, [1, 2]) == 0
    assert net.events == [
        ("get", "https://www.gutenberg.org/cache/epub/1/pg1.txt"),
        ("sleep", 2.0),
        ("get", "https://www.gutenberg.org/cache/epub/2/pg2.txt"),
    ]
    assert (tmp_path / "raw" / "1.txt").read_text(encoding="utf-8") == BODY
    ua = net.user_agents[0]
    assert ua is not None and ua.startswith("gutensearch/") and "@" not in ua
    m = manifest(tmp_path)
    assert [s["id"] for s in m["successes"]] == [1, 2]
    assert m["failures"] == [] and m["blocked"] is None


def test_custom_delay_is_used(tmp_path: Path, fake_net: Callable[..., FakeNet]) -> None:
    net = fake_net({1: [b"a"], 2: [b"b"], 3: [b"c"]})
    assert run_cli(tmp_path, [1, 2, 3], "--delay", "5") == 0
    assert [arg for kind, arg in net.events if kind == "sleep"] == [5.0, 5.0]


def test_latin1_download_is_decoded(tmp_path: Path, fake_net: Callable[..., FakeNet]) -> None:
    fake_net({7: [GUTENBERG_TEXT.encode("latin-1", errors="ignore")]})
    assert run_cli(tmp_path, [7]) == 0
    assert "Café au lait" in (tmp_path / "raw" / "7.txt").read_text(encoding="utf-8")


def test_existing_files_are_skipped(tmp_path: Path, fake_net: Callable[..., FakeNet]) -> None:
    out = tmp_path / "raw"
    out.mkdir()
    (out / "1.txt").write_text("already here\n", encoding="utf-8")
    net = fake_net({2: [b"two"]})
    assert run_cli(tmp_path, [1, 2]) == 0
    assert net.gets == ["https://www.gutenberg.org/cache/epub/2/pg2.txt"]
    assert ("sleep", 2.0) not in net.events  # one request only: no delay needed
    assert (out / "1.txt").read_text(encoding="utf-8") == "already here\n"
    m = manifest(tmp_path)
    assert [(s["id"], s["skipped"]) for s in m["successes"]] == [(1, True), (2, False)]


def test_404_recorded_and_run_continues(tmp_path: Path, fake_net: Callable[..., FakeNet]) -> None:
    net = fake_net({1: [404], 2: [b"two"]})
    assert run_cli(tmp_path, [1, 2]) == 0
    assert len(net.gets) == 2  # no retry on 404
    assert not (tmp_path / "raw" / "1.txt").exists()
    assert (tmp_path / "raw" / "2.txt").exists()
    m = manifest(tmp_path)
    assert m["failures"] == [
        {"id": 1, "title": "Book 1", "author": "Author 1", "reason": "HTTP 404"}
    ]
    assert [s["id"] for s in m["successes"]] == [2]


@pytest.mark.parametrize("code", [403, 429])
def test_block_status_aborts_run(
    tmp_path: Path,
    fake_net: Callable[..., FakeNet],
    capsys: pytest.CaptureFixture[str],
    code: int,
) -> None:
    net = fake_net({1: [b"one"], 2: [code], 3: [b"three"]})
    rc = run_cli(tmp_path, [1, 2, 3])
    assert rc != 0 and rc == download.BLOCKED_EXIT
    assert len(net.gets) == 2  # no retry, book 3 never requested
    assert "STOPPED" in capsys.readouterr().err
    assert (tmp_path / "raw" / "1.txt").exists()
    m = manifest(tmp_path)
    assert f"HTTP {code}" in m["blocked"]
    assert [f["id"] for f in m["failures"]] == [2]


def test_html_block_page_aborts_run(tmp_path: Path, fake_net: Callable[..., FakeNet]) -> None:
    page = b"<!DOCTYPE html><html><body>Access denied</body></html>"
    net = fake_net({1: [(page, "text/html; charset=utf-8")], 2: [b"two"]})
    assert run_cli(tmp_path, [1, 2]) == download.BLOCKED_EXIT
    assert len(net.gets) == 1
    assert not (tmp_path / "raw" / "1.txt").exists()
    # an HTML body served as text/plain is caught as well
    net = fake_net({3: [page]})
    assert run_cli(tmp_path, [3]) == download.BLOCKED_EXIT


def test_html_sniffing_bom_and_head() -> None:
    sniff = download.looks_like_html
    assert sniff(b"\xef\xbb\xbf  \n<!DOCTYPE html><html></html>", "text/plain")
    assert sniff(b"\xef\xbb\xbf<html><body>x</body></html>", None)
    assert sniff(b"\n<head><title>Blocked</title></head>", "text/plain")
    assert sniff(b"  <TITLE>Captcha</TITLE>", None)
    assert not sniff("\ufeffThe Project Gutenberg eBook of X\n".encode(), "text/plain")
    assert not sniff(b"A tale of <html> tags", "text/plain")


def test_5xx_retried_with_backoff(tmp_path: Path, fake_net: Callable[..., FakeNet]) -> None:
    net = fake_net({1: [503, 500, GUTENBERG_TEXT.encode()]})
    assert run_cli(tmp_path, [1]) == 0
    assert net.events == [
        ("get", "https://www.gutenberg.org/cache/epub/1/pg1.txt"),
        ("sleep", 4.0),
        ("get", "https://www.gutenberg.org/cache/epub/1/pg1.txt"),
        ("sleep", 8.0),
        ("get", "https://www.gutenberg.org/cache/epub/1/pg1.txt"),
    ]
    assert (tmp_path / "raw" / "1.txt").read_text(encoding="utf-8") == BODY


def test_5xx_exhausted_is_a_failure(tmp_path: Path, fake_net: Callable[..., FakeNet]) -> None:
    net = fake_net({1: [502, 502], 2: [b"two"]})
    assert run_cli(tmp_path, [1, 2], "--retries", "1") == 0
    assert len(net.gets) == 3
    assert manifest(tmp_path)["failures"][0]["reason"] == "HTTP 502"


def test_network_error_recorded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(req: urllib.request.Request, timeout: float | None = None) -> None:
        raise urllib.error.URLError("no route")

    monkeypatch.setattr(urllib.request, "urlopen", fail)
    monkeypatch.setattr(download.time, "sleep", lambda s: None)
    assert run_cli(tmp_path, [1]) == 0
    assert "no route" in manifest(tmp_path)["failures"][0]["reason"]


def test_incomplete_read_retried_then_recorded(
    tmp_path: Path, fake_net: Callable[..., FakeNet]
) -> None:
    broken = http.client.IncompleteRead(b"partial", 100)
    net = fake_net(
        {
            1: [broken, GUTENBERG_TEXT.encode()],  # retried like a 5xx, then succeeds
            2: [http.client.IncompleteRead(b"", 10), http.client.IncompleteRead(b"", 10)],
            3: [b"three"],
        }
    )
    assert run_cli(tmp_path, [1, 2, 3], "--retries", "1") == 0
    sleeps = [arg for kind, arg in net.events if kind == "sleep"]
    assert sleeps == [4.0, 2.0, 4.0, 2.0]  # backoff on retries, plain delay between books
    assert (tmp_path / "raw" / "1.txt").read_text(encoding="utf-8") == BODY
    assert not (tmp_path / "raw" / "2.txt").exists()
    m = manifest(tmp_path)
    assert [s["id"] for s in m["successes"]] == [1, 3]
    assert [f["id"] for f in m["failures"]] == [2]
    assert "IncompleteRead" in m["failures"][0]["reason"]


def test_manifest_merged_across_runs(tmp_path: Path, fake_net: Callable[..., FakeNet]) -> None:
    fake_net({1: [b"one"], 2: [404]})
    assert run_cli(tmp_path, [1, 2, 3], "--limit", "2") == 0
    first = manifest(tmp_path)
    assert [s["id"] for s in first["successes"]] == [1]
    assert [f["id"] for f in first["failures"]] == [2]
    # second run: book 2 now succeeds (its failure is replaced), book 3 is new, book 1 skipped
    fake_net({2: [b"two"], 3: [404]})
    assert run_cli(tmp_path, [2, 3]) == 0
    m = manifest(tmp_path)
    assert sorted(s["id"] for s in m["successes"]) == [1, 2]
    assert [f["id"] for f in m["failures"]] == [3]
    # a corrupt manifest is ignored, not fatal
    (tmp_path / "raw" / "manifest.json").write_text("{not json", encoding="utf-8")
    fake_net({})
    assert run_cli(tmp_path, [1]) == 0
    assert [(s["id"], s["skipped"]) for s in manifest(tmp_path)["successes"]] == [(1, True)]
