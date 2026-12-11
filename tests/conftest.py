"""Shared test fixtures: tiny Gutenberg-style texts and a mini catalog."""

from __future__ import annotations

import csv
import shutil
from pathlib import Path

import pytest

FIXTURES_DIR = Path(__file__).parent / "fixtures"
CATALOG_CSV = FIXTURES_DIR / "catalog.csv"


@pytest.fixture
def fixtures_dir() -> Path:
    """Read-only directory holding the fixture books and catalog.csv."""
    return FIXTURES_DIR


@pytest.fixture
def catalog_rows() -> list[dict[str, str]]:
    """Rows of the mini catalog (id, title, author, language, filename)."""
    with CATALOG_CSV.open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


@pytest.fixture
def book_paths(catalog_rows: list[dict[str, str]]) -> dict[str, Path]:
    """Book id -> path of its fixture text (Gutenberg START/END markers included)."""
    return {row["id"]: FIXTURES_DIR / row["filename"] for row in catalog_rows}


@pytest.fixture
def raw_corpus(tmp_path: Path) -> Path:
    """Writable copy of the fixture books and catalog.csv, laid out like data/raw/."""
    dest = tmp_path / "raw"
    shutil.copytree(FIXTURES_DIR, dest)
    return dest
