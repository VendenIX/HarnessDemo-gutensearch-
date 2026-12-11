"""Tests of the inverted index: hand-computed postings, round-trip, format version, CLI."""

from __future__ import annotations

import gzip
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from gutensearch.__main__ import main
from gutensearch.index import (
    FORMAT_VERSION,
    INDEX_FILENAME,
    Index,
    IndexFormatError,
    build_index,
)

# Catalog order: 11, 84, 98, 1342, 1661, 2701 -> internal doc ids 0..5.
ALICE, TALE, MOBY = 0, 2, 5


@pytest.fixture
def index(raw_corpus: Path) -> Index:
    return build_index(raw_corpus, raw_corpus / "catalog.csv")


def test_docs_metadata(index: Index, raw_corpus: Path) -> None:
    assert index.N == 6
    assert [d.id for d in index.docs] == [11, 84, 98, 1342, 1661, 2701]
    tale = index.docs[TALE]
    assert (tale.title, tale.author) == ("A Tale of Two Cities", "Charles Dickens")
    assert Path(tale.path) == (raw_corpus / "98.txt").resolve()
    assert index.docs[MOBY].title == "Moby Dick; Or, The Whale"


def test_hand_computed_lengths(index: Index) -> None:
    # 98: book first recalled life | best times worst times age wisdom age foolishness |
    #     tale two cities london paris revolution swept france
    assert index.docs[TALE].length == 20
    # 11: chapter rabbit hole alice beginning get tired sitting sister bank suddenly white
    #     rabbit pink eyes ran close took watch waistcoat pocket alice followed hole
    assert index.docs[ALICE].length == 25
    # 2701: chapter loomings call ishmael years ago never mind long precisely little money
    #       purse thought sail little see watery part world captain ahab hunted white whale
    assert index.docs[MOBY].length == 25
    assert index.avgdl == pytest.approx(sum(d.length for d in index.docs) / 6)


def test_hand_computed_postings(index: Index) -> None:
    assert index.postings["times"] == [(TALE, 2)]
    assert index.postings["age"] == [(TALE, 2)]
    assert index.postings["paris"] == [(TALE, 1)]
    assert index.postings["rabbit"] == [(ALICE, 3)]
    assert index.postings["hole"] == [(ALICE, 2)]
    assert index.postings["little"] == [(MOBY, 2)]
    assert index.postings["white"] == [(ALICE, 1), (MOBY, 1)]
    # Boilerplate outside the START/END markers, stopwords and 1-letter terms are not indexed.
    for absent in ("license", "dickens", "gutenberg", "ebook", "the", "it", "i"):
        assert absent not in index.postings
    # tf sums match doc lengths; postings sorted by doc id.
    totals = [0] * index.N
    for plist in index.postings.values():
        assert [d for d, _ in plist] == sorted({d for d, _ in plist})
        for doc_id, tf in plist:
            totals[doc_id] += tf
    assert totals == [d.length for d in index.docs]


def test_missing_book_is_skipped(raw_corpus: Path) -> None:
    (raw_corpus / "84.txt").unlink()
    idx = build_index(raw_corpus, raw_corpus / "catalog.csv")
    assert idx.N == 5 and idx.skipped == [84]
    assert 84 not in [d.id for d in idx.docs]


def test_id_only_catalog_and_stripped_bodies(tmp_path: Path) -> None:
    raw = tmp_path / "raw"
    raw.mkdir()
    (raw / "7.txt").write_text("Whales and whales.\n", encoding="utf-8")
    catalog = tmp_path / "catalog.csv"
    catalog.write_text("id,title,author\n7,Seven,Someone\n", encoding="utf-8")
    idx = build_index(raw, catalog)
    assert idx.postings == {"whales": [(0, 2)]}
    assert idx.docs[0].length == 2


def test_round_trip(index: Index, tmp_path: Path) -> None:
    written = index.save(tmp_path / "idx")
    assert written == tmp_path / "idx" / INDEX_FILENAME
    loaded = Index.load(tmp_path / "idx")
    assert loaded == index
    assert loaded.N == index.N and loaded.avgdl == index.avgdl
    assert Index.load(written) == index


def test_wrong_version_raises(index: Index, tmp_path: Path) -> None:
    path = index.save(tmp_path)
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        data = json.load(fh)
    assert data["version"] == FORMAT_VERSION
    data["version"] = FORMAT_VERSION + 1
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        json.dump(data, fh)
    with pytest.raises(IndexFormatError, match="unsupported index format version"):
        Index.load(path)


def test_not_an_index_raises(tmp_path: Path) -> None:
    bad = tmp_path / "bad.json.gz"
    bad.write_bytes(b"plain text")
    with pytest.raises(IndexFormatError):
        Index.load(bad)
    with gzip.open(bad, "wt", encoding="utf-8") as fh:
        json.dump({"version": FORMAT_VERSION}, fh)
    with pytest.raises(IndexFormatError, match="format"):
        Index.load(bad)


def test_cli_builds_index(
    raw_corpus: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "index"
    code = main(["index", "--raw", str(raw_corpus), "--catalog",
                 str(raw_corpus / "catalog.csv"), "--out", str(out)])
    assert code == 0
    assert "indexed 6 books" in capsys.readouterr().out
    assert Index.load(out) == build_index(raw_corpus, raw_corpus / "catalog.csv")


def test_cli_missing_catalog(tmp_path: Path) -> None:
    assert main(["index", "--raw", str(tmp_path), "--catalog", str(tmp_path / "no.csv"),
                 "--out", str(tmp_path / "o")]) == 1


def _rewrite(path: Path, edit: Callable[[dict[str, Any]], None]) -> None:
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        data = json.load(fh)
    edit(data)
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        json.dump(data, fh)


@pytest.mark.parametrize("version", [True, 1.0, "1"])
def test_non_int_version_rejected(index: Index, tmp_path: Path, version: object) -> None:
    path = index.save(tmp_path)
    _rewrite(path, lambda d: d.__setitem__("version", version))
    with pytest.raises(IndexFormatError, match="unsupported index format version"):
        Index.load(path)


@pytest.mark.parametrize("n", [5, 7, 6.0, True, None])
def test_n_mismatch_rejected(index: Index, tmp_path: Path, n: object) -> None:
    assert index.N == 6
    path = index.save(tmp_path)
    _rewrite(path, lambda d: d.__setitem__("N", n))
    with pytest.raises(IndexFormatError, match="corrupt index: N="):
        Index.load(path)


def _first_term(d: dict[str, Any]) -> str:
    return next(iter(d["postings"]))


CORRUPTIONS: dict[str, Callable[[dict[str, Any]], None]] = {
    "no docs": lambda d: d.pop("docs"),
    "no postings": lambda d: d.pop("postings"),
    "doc without title": lambda d: d["docs"][0].pop("title"),
    "doc title not str": lambda d: d["docs"][0].__setitem__("title", 3),
    "doc length float": lambda d: d["docs"][0].__setitem__("length", 2.5),
    "docs not a list": lambda d: d.__setitem__("docs", 3),
    "postings not a dict": lambda d: d.__setitem__("postings", []),
    "odd posting list": lambda d: d["postings"][_first_term(d)].append(0),
    "doc id >= N": lambda d: d["postings"].__setitem__(_first_term(d), [6, 1]),
    "negative doc id": lambda d: d["postings"].__setitem__(_first_term(d), [-1, 1]),
    "tf not int": lambda d: d["postings"].__setitem__(_first_term(d), [0, "x"]),
}


@pytest.mark.parametrize("name", sorted(CORRUPTIONS))
def test_corrupt_index_rejected(index: Index, tmp_path: Path, name: str) -> None:
    path = index.save(tmp_path)
    _rewrite(path, CORRUPTIONS[name])
    with pytest.raises(IndexFormatError, match="corrupt index"):
        Index.load(path)


@pytest.mark.parametrize(
    "catalog",
    ["id,title,author\n11,A,B\n11,C,D\n", "id,title,author\nx,A,B\n", "title,author\nA,B\n"],
)
def test_cli_bad_catalog_exits_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], catalog: str
) -> None:
    cat = tmp_path / "catalog.csv"
    cat.write_text(catalog, encoding="utf-8")
    code = main(["index", "--raw", str(tmp_path), "--catalog", str(cat),
                 "--out", str(tmp_path / "o")])
    assert code == 1
    assert "bad catalog" in capsys.readouterr().err
