"""Benchmark harness: metrics, percentiles, timing loop and report consistency."""

from __future__ import annotations

import json
import statistics
from pathlib import Path
from typing import Any

import pytest

from gutensearch import bench
from gutensearch.__main__ import main


def test_precision_at_10_divides_by_10() -> None:
    assert bench.precision_at_k([1, 2, 3], [2]) == pytest.approx(0.1)
    assert bench.precision_at_k(list(range(20)), [0, 5, 15]) == pytest.approx(0.2)
    assert bench.precision_at_k([], [1]) == 0.0
    # duplicates in the ranking count once
    assert bench.precision_at_k([2, 2, 2], [2]) == pytest.approx(0.1)


def test_recall_at_10() -> None:
    assert bench.recall_at_k([1, 2, 3], [2, 99]) == pytest.approx(0.5)
    assert bench.recall_at_k(list(range(20)), [0, 15]) == pytest.approx(0.5)
    assert bench.recall_at_k([7], [7]) == 1.0
    with pytest.raises(ValueError):
        bench.recall_at_k([1], [])


def test_percentiles_inclusive_method() -> None:
    samples = [float(x) for x in range(1, 101)]  # 1..100
    p50, p95 = bench.percentiles(samples)
    assert p50 == pytest.approx(50.5)
    assert p95 == pytest.approx(95.05)
    assert bench.percentiles([1.0, 3.0]) == (pytest.approx(2.0), pytest.approx(2.9))
    assert bench.percentiles([4.0]) == (4.0, 4.0)
    with pytest.raises(ValueError):
        bench.percentiles([])


def test_percentiles_match_statistics_median() -> None:
    samples = [5.0, 1.0, 9.0, 2.0, 7.0]
    assert bench.percentiles(samples)[0] == pytest.approx(statistics.median(samples))


def test_time_queries_warmup_and_reps() -> None:
    calls: list[str] = []

    def run(q: str) -> list[int]:
        calls.append(q)
        return [len(calls)]

    ranked, lat = bench.time_queries(run, ["a", "b"], warmup=1, reps=3)
    assert calls == ["a"] * 4 + ["b"] * 4
    assert ranked == [[4], [8]]
    assert [len(x) for x in lat] == [3, 3]
    assert all(x >= 0 for xs in lat for x in xs)
    with pytest.raises(ValueError):
        bench.time_queries(run, ["a"], warmup=0, reps=0)


def test_summarize() -> None:
    system, rows = bench.summarize(
        1.5, [[1, 2], [3]], [[1.0, 3.0], [2.0, 4.0]], [[2], [9, 3]]
    )
    assert system["prep_s"] == 1.5
    assert system["mean_p_at_10"] == pytest.approx(0.1)
    assert system["mean_recall_at_10"] == pytest.approx(0.75)
    assert system["p50_ms"] == pytest.approx(2.5)
    assert system["samples"] == 4
    assert [r["median_ms"] for r in rows] == [2.0, 3.0]


QUERIES = [
    {"query": "Ahab whale", "relevant": [2701], "why": "x"},
    {"query": "Elizabeth Darcy", "relevant": [1342], "why": "x"},
    {"query": "Sherlock Holmes", "relevant": [1661, 98], "why": "x"},
]


def _numbers(report: dict[str, Any]) -> None:
    for name in ("bm25", "grep"):
        s = report["systems"][name]
        for key in ("prep_s", "p50_ms", "p95_ms", "mean_p_at_10", "mean_recall_at_10"):
            assert isinstance(s[key], float), (name, key)
        assert 0.0 <= s["mean_p_at_10"] <= 1.0
        assert 0.0 <= s["mean_recall_at_10"] <= 1.0


def test_run_benchmark_on_fixtures(raw_corpus: Path) -> None:
    report = bench.run_benchmark(
        raw_corpus, raw_corpus / "catalog.csv", QUERIES, warmup=0, reps=2, snippet_reps=1
    )
    _numbers(report)
    assert report["corpus"]["books_indexed"] == 6
    assert report["corpus"]["files_scanned"] == 6
    assert "snippets_p50_ms" in report["systems"]["bm25"]
    assert report["systems"]["bm25"]["samples"] == 6
    first = report["queries"][0]
    assert first["bm25"]["top10"][0] == 2701
    assert first["grep"]["top10"][0] == 2701
    assert first["bm25"]["recall_at_10"] == 1.0


def test_cli_writes_matching_md_and_json(raw_corpus: Path, tmp_path: Path) -> None:
    qpath = tmp_path / "q.json"
    qpath.write_text(json.dumps(QUERIES), encoding="utf-8")
    out = tmp_path / "reports"
    code = main([
        "bench", "--raw", str(raw_corpus), "--catalog", str(raw_corpus / "catalog.csv"),
        "--queries", str(qpath), "--out", str(out), "--warmup", "0", "--reps", "2",
    ])
    assert code == 0
    report = json.loads((out / "benchmark.json").read_text(encoding="utf-8"))
    md = (out / "benchmark.md").read_text(encoding="utf-8")
    _numbers(report)
    assert report["command"].startswith("python -m gutensearch bench")
    rows = {line.split("|")[1].strip(): line for line in md.splitlines()
            if line.startswith("| BM25 |") or line.startswith("| grep |")}
    assert set(rows) == {"BM25", "grep"}
    for name, label in (("bm25", "BM25"), ("grep", "grep")):
        cells = [c.strip() for c in rows[label].split("|")[2:7]]
        s = report["systems"][name]
        assert float(cells[0]) == pytest.approx(s["prep_s"], abs=1e-3)
        assert float(cells[1]) == pytest.approx(s["p50_ms"], rel=1e-2, abs=1e-3)
        assert float(cells[2]) == pytest.approx(s["p95_ms"], rel=1e-2, abs=1e-3)
        assert float(cells[3]) == pytest.approx(s["mean_p_at_10"], abs=1e-3)
        assert float(cells[4]) == pytest.approx(s["mean_recall_at_10"], abs=1e-3)
    assert "Python" in md and "Command:" in md and "Date:" in md


def test_cli_missing_inputs(tmp_path: Path) -> None:
    assert main(["bench", "--raw", str(tmp_path / "nope")]) == 1


REPORTS = Path(__file__).resolve().parents[1] / "reports"


@pytest.mark.skipif(not (REPORTS / "benchmark.json").exists(), reason="no committed report")
def test_committed_report_md_matches_json() -> None:
    report = json.loads((REPORTS / "benchmark.json").read_text(encoding="utf-8"))
    md = (REPORTS / "benchmark.md").read_text(encoding="utf-8")
    assert md == bench.render_markdown(report, report["command"])
    assert report["corpus"]["books_indexed"] >= 280
    assert len(report["queries"]) == 20
