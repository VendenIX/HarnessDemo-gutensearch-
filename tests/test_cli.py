"""Tests of the ``search`` CLI: result cap, ordering, highlight markers, missing index."""

from __future__ import annotations

import io
import re
import subprocess
import sys
from pathlib import Path

import pytest

from gutensearch import cli
from gutensearch.__main__ import main as gs_main
from gutensearch.index import Index, build_index
from gutensearch.ranking import search
from gutensearch.tokenizer import normalize, tokenize

RESULT_RE = re.compile(r"^\s*(\d+)\. +(-?\d+\.\d+)  (.+)$")


@pytest.fixture
def fixture_index(raw_corpus: Path, tmp_path: Path) -> Path:
    """Index of the 6 fixture books, saved under tmp_path/index."""
    out = tmp_path / "index"
    build_index(raw_corpus, raw_corpus / "catalog.csv").save(out)
    return out


@pytest.fixture
def many_index(tmp_path: Path) -> Path:
    """15 small books that all contain 'lantern' (tf = i + 1), more than the 10-hit cap."""
    src = tmp_path / "many"
    src.mkdir()
    index = Index()
    for i in range(15):
        path = src / f"{i}.txt"
        text = "The keeper lit his lantern. " * (i + 1) + "Then the night fell on the moor."
        path.write_text(text, encoding="utf-8")
        index.add(1000 + i, f"Book {i}", f"Author {i}", str(path), tokenize(text))
    out = tmp_path / "many_index"
    index.save(out)
    return out


def _results(output: str) -> list[tuple[int, float, str]]:
    rows = []
    for line in output.splitlines():
        m = RESULT_RE.match(line)
        if m:
            rows.append((int(m.group(1)), float(m.group(2)), m.group(3)))
    return rows


def _snippets(output: str) -> list[str]:
    return [line.strip() for line in output.splitlines() if line.startswith("    ")]


def test_at_most_ten_results_ordered(many_index: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["lantern", "--index", str(many_index), "--color", "never"]) == 0
    out = capsys.readouterr().out
    rows = _results(out)
    assert len(rows) == 10
    assert [r[0] for r in rows] == list(range(1, 11))
    scores = [r[1] for r in rows]
    assert scores == sorted(scores, reverse=True)
    # Highest term frequency wins: Book 14 first.
    assert rows[0][2] == "Book 14 - Author 14"


def test_output_matches_ranking_and_brackets(
    fixture_index: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    query = "whale sea"
    assert cli.main([*query.split(), "--index", str(fixture_index), "--color", "never"]) == 0
    out = capsys.readouterr().out
    rows = _results(out)
    expected = search(Index.load(fixture_index), query)
    assert 0 < len(rows) <= 10
    assert [r[2] for r in rows] == [f"{h.title} - {h.author}" for h in expected]
    assert [r[1] for r in rows] == [pytest.approx(round(h.score, 4)) for h in expected]
    snippets = _snippets(out)
    assert len(snippets) == len(expected)
    assert "\x1b[" not in out
    for snippet in snippets:
        marked = re.findall(r"\[([^\[\]]+)\]", snippet)
        assert marked, snippet
        assert all(normalize(word) in {"whale", "sea"} for word in marked)


def test_color_always_uses_ansi_bold(
    fixture_index: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["whale", "--index", str(fixture_index), "--color", "always"]) == 0
    out = capsys.readouterr().out
    assert cli.BOLD in out and cli.RESET in out
    marked = re.findall(re.escape(cli.BOLD) + r"(.*?)" + re.escape(cli.RESET), out)
    assert any(normalize(word) == "whale" for word in marked)


def test_color_auto_follows_tty(
    many_index: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    class FakeTTY(io.StringIO):
        def isatty(self) -> bool:
            return True

    tty = FakeTTY()
    monkeypatch.setattr(sys, "stdout", tty)
    assert cli.main(["lantern", "--index", str(many_index)]) == 0
    assert cli.BOLD in tty.getvalue()

    pipe = io.StringIO()
    monkeypatch.setattr(sys, "stdout", pipe)
    assert cli.main(["lantern", "--index", str(many_index)]) == 0
    assert cli.BOLD not in pipe.getvalue()
    assert "[lantern]" in pipe.getvalue()


def test_highlight_spans() -> None:
    assert cli.highlight("a whale and a sea", [(2, 7), (14, 17)], False) == (
        "a [whale] and a [sea]"
    )
    assert cli.highlight("whale", [(0, 5)], True) == f"{cli.BOLD}whale{cli.RESET}"
    assert cli.highlight("plain", [], False) == "plain"


def test_missing_index_message_and_exit_code(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "nowhere"
    assert cli.main(["whale", "--index", str(missing)]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "no index found" in captured.err
    assert "python -m gutensearch index" in captured.err


def test_corrupt_index_exit_code(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    bad = tmp_path / "index.json.gz"
    bad.write_bytes(b"not gzip")
    assert cli.main(["whale", "--index", str(bad)]) == 1
    assert "cannot load index" in capsys.readouterr().err


def test_no_results(many_index: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["zzyzx", "--index", str(many_index)]) == 0
    assert "no results" in capsys.readouterr().out


def test_registry_subcommand(many_index: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code = gs_main(["search", "lantern", "--index", str(many_index), "--color", "never", "-k", "3"])
    assert code == 0
    assert len(_results(capsys.readouterr().out)) == 3


def test_registry_missing_index_subprocess(tmp_path: Path) -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "gutensearch", "search", "whale", "--index", str(tmp_path / "x")],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 1
    assert "no index found" in proc.stderr
