"""Schema of the frozen evaluation queries bench/queries.json against data/catalog.csv."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
QUERIES = ROOT / "bench" / "queries.json"
CATALOG = ROOT / "data" / "catalog.csv"


@pytest.fixture(scope="module")
def queries() -> list[dict[str, Any]]:
    data = json.loads(QUERIES.read_text(encoding="utf-8"))
    assert isinstance(data, list)
    return data


@pytest.fixture(scope="module")
def catalog_ids() -> set[int]:
    with CATALOG.open(newline="", encoding="utf-8") as fh:
        return {int(row["id"]) for row in csv.DictReader(fh)}


def test_twenty_queries(queries: list[dict[str, Any]]) -> None:
    assert len(queries) == 20


def test_each_entry_has_exactly_the_schema_keys(queries: list[dict[str, Any]]) -> None:
    for q in queries:
        assert isinstance(q, dict)
        assert set(q) == {"query", "relevant", "why"}, q


def test_field_types(queries: list[dict[str, Any]]) -> None:
    for q in queries:
        assert isinstance(q["query"], str) and q["query"].strip(), q
        assert isinstance(q["why"], str) and q["why"].strip(), q
        rel = q["relevant"]
        assert isinstance(rel, list) and rel, q
        assert all(type(x) is int for x in rel), q
        assert len(set(rel)) == len(rel), q


def test_queries_unique(queries: list[dict[str, Any]]) -> None:
    texts = [q["query"].strip().lower() for q in queries]
    assert len(set(texts)) == len(texts)


def test_relevant_books_are_in_catalog(
    queries: list[dict[str, Any]], catalog_ids: set[int]
) -> None:
    missing = [(q["query"], x) for q in queries for x in q["relevant"] if x not in catalog_ids]
    assert not missing
