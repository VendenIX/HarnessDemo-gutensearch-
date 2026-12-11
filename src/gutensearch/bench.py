"""``bench`` subcommand: BM25 vs the naive grep baseline (:mod:`gutensearch.baseline`).

Measures, in one process (one core):

- preparation time: building the BM25 index in memory from ``--raw`` and ``--catalog`` (not
  saved), vs listing the ``<id>.txt`` files for grep;
- per-query latency over the queries of ``--queries``: ``--warmup`` untimed passes, then
  ``--reps`` timed repetitions; p50/p95 in ms over all samples with
  ``statistics.quantiles(n=100, method="inclusive")``. BM25 is timed with ``snippets=False``
  (decision D-003); with ``--snippet-reps > 0`` BM25 with snippets is timed as an extra column;
- quality: P@10 (relevant books in the top 10 / 10) and recall@10 (relevant in top 10 /
  number of relevant), per query and mean.

Writes ``<out>/benchmark.md`` and ``<out>/benchmark.json``; the Markdown is rendered from the
same dict as the JSON, so the numbers match (rounded in the Markdown).
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import platform
import shlex
import statistics
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from gutensearch import baseline, ranking
from gutensearch.index import DEFAULT_CATALOG, DEFAULT_RAW, build_index

DEFAULT_QUERIES = Path("bench/queries.json")
DEFAULT_OUT = Path("reports")
K = 10


# --------------------------------------------------------------------------- metrics


def precision_at_k(ranked: Sequence[int], relevant: Sequence[int], k: int = K) -> float:
    """Relevant ids among the first ``k`` of ``ranked``, divided by ``k`` (not by len)."""
    if k <= 0:
        raise ValueError("k must be positive")
    rel = set(relevant)
    return sum(1 for book in list(dict.fromkeys(ranked))[:k] if book in rel) / k


def recall_at_k(ranked: Sequence[int], relevant: Sequence[int], k: int = K) -> float:
    """Relevant ids among the first ``k`` of ``ranked``, divided by the number of relevant."""
    rel = set(relevant)
    if not rel:
        raise ValueError("relevant must not be empty")
    return sum(1 for book in list(dict.fromkeys(ranked))[:k] if book in rel) / len(rel)


def percentiles(samples: Sequence[float]) -> tuple[float, float]:
    """(p50, p95) of ``samples`` with ``statistics.quantiles(n=100, method="inclusive")``."""
    if not samples:
        raise ValueError("no samples")
    if len(samples) == 1:
        return samples[0], samples[0]
    cuts = statistics.quantiles(samples, n=100, method="inclusive")
    return cuts[49], cuts[94]


# --------------------------------------------------------------------------- running


def load_queries(path: str | os.PathLike[str]) -> list[dict[str, Any]]:
    with Path(path).open(encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, list):
        raise ValueError(f"{path}: expected a JSON list")
    return data


def time_queries(
    run: Callable[[str], list[int]], queries: Sequence[str], warmup: int, reps: int
) -> tuple[list[list[int]], list[list[float]]]:
    """Run every query ``warmup`` times untimed then ``reps`` times timed.

    Returns, per query, the ranked ids of the last run and the latencies in ms.
    """
    if reps < 1:
        raise ValueError("reps must be >= 1")
    ranked: list[list[int]] = []
    latencies: list[list[float]] = []
    for query in queries:
        for _ in range(warmup):
            run(query)
        samples = []
        ids: list[int] = []
        for _ in range(reps):
            start = time.perf_counter()
            ids = run(query)
            samples.append((time.perf_counter() - start) * 1000.0)
        ranked.append(ids)
        latencies.append(samples)
    return ranked, latencies


def summarize(
    prep_s: float,
    ranked: Sequence[Sequence[int]],
    latencies: Sequence[Sequence[float]],
    relevant: Sequence[Sequence[int]],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """System-level summary and per-query rows."""
    per_query: list[dict[str, Any]] = []
    for ids, lat, rel in zip(ranked, latencies, relevant, strict=True):
        per_query.append({
            "top10": list(ids[:K]),
            "p_at_10": precision_at_k(ids, rel),
            "recall_at_10": recall_at_k(ids, rel),
            "median_ms": statistics.median(lat),
        })
    flat = [x for lat in latencies for x in lat]
    p50, p95 = percentiles(flat)
    n = len(per_query)
    system = {
        "prep_s": prep_s,
        "p50_ms": p50,
        "p95_ms": p95,
        "mean_p_at_10": sum(r["p_at_10"] for r in per_query) / n,
        "mean_recall_at_10": sum(r["recall_at_10"] for r in per_query) / n,
        "samples": len(flat),
    }
    return system, per_query


def machine_info() -> dict[str, Any]:
    return {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor() or "unknown",
        "cpu_count": os.cpu_count(),
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
    }


def run_benchmark(
    raw: Path,
    catalog: Path,
    queries: Sequence[dict[str, Any]],
    *,
    warmup: int = 1,
    reps: int = 5,
    snippet_reps: int = 0,
    log: Callable[[str], None] = lambda _msg: None,
) -> dict[str, Any]:
    """Run both systems and return the report dict (see module docstring)."""
    texts = [str(q["query"]) for q in queries]
    relevant = [[int(x) for x in q["relevant"]] for q in queries]

    log("building BM25 index in memory ...")
    start = time.perf_counter()
    index = build_index(raw, catalog)
    bm25_prep = time.perf_counter() - start
    log(f"  {index.N} books in {bm25_prep:.1f} s")

    start = time.perf_counter()
    books = baseline.list_books(raw)
    grep_prep = time.perf_counter() - start

    def bm25_run(q: str) -> list[int]:
        return [h.book_id for h in ranking.search(index, q, K, snippets=False)]

    def bm25_snip_run(q: str) -> list[int]:
        return [h.book_id for h in ranking.search(index, q, K, snippets=True)]

    def grep_run(q: str) -> list[int]:
        return [h.book_id for h in baseline.search(books, q, K)]

    log("timing BM25 ...")
    b_ranked, b_lat = time_queries(bm25_run, texts, warmup, reps)
    bm25, bm25_rows = summarize(bm25_prep, b_ranked, b_lat, relevant)
    if snippet_reps > 0:
        log("timing BM25 with snippets ...")
        _, s_lat = time_queries(bm25_snip_run, texts, warmup, snippet_reps)
        s50, s95 = percentiles([x for lat in s_lat for x in lat])
        bm25["snippets_p50_ms"] = s50
        bm25["snippets_p95_ms"] = s95
    log("timing grep ...")
    g_ranked, g_lat = time_queries(grep_run, texts, warmup, reps)
    grep, grep_rows = summarize(grep_prep, g_ranked, g_lat, relevant)

    corpus_bytes = sum(path.stat().st_size for _, path in books)
    rows = []
    for q, rel, b, g in zip(texts, relevant, bm25_rows, grep_rows, strict=True):
        rows.append({"query": q, "relevant": rel, "bm25": b, "grep": g})
    return {
        "date": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "machine": machine_info(),
        "corpus": {
            "raw_dir": str(raw),
            "books_indexed": index.N,
            "files_scanned": len(books),
            "bytes": corpus_bytes,
            "terms": len(index.postings),
        },
        "settings": {
            "k": K, "warmup": warmup, "reps": reps, "snippet_reps": snippet_reps,
            "k1": ranking.DEFAULT_K1,
            "b": ranking.DEFAULT_B,
            "percentiles": 'statistics.quantiles(n=100, method="inclusive") over all samples',
            "processes": 1,
        },
        "systems": {"bm25": bm25, "grep": grep},
        "queries": rows,
    }


# --------------------------------------------------------------------------- report


def _ms(x: float) -> str:
    return f"{x:.3f}" if x < 10 else f"{x:.1f}"


def render_markdown(report: dict[str, Any], command: str) -> str:
    s = report["systems"]
    m = report["machine"]
    c = report["corpus"]
    st = report["settings"]
    snip = "snippets_p50_ms" in s["bm25"]
    lines = [
        "# Benchmark: BM25 vs naive grep baseline",
        "",
        f"- Date: {report['date']}",
        f"- Command: `{command}`",
        f"- Machine: {m['platform']}, {m['machine']}, {m['cpu_count']} logical CPUs "
        "(benchmark runs in 1 process, 1 core)",
        f"- Python: {m['implementation']} {m['python']}",
        f"- Corpus: {c['books_indexed']} books indexed, {c['files_scanned']} files scanned by "
        f"grep, {c['bytes'] / 1e6:.1f} MB, {c['terms']} distinct terms",
        f"- Protocol: {len(report['queries'])} queries (bench/queries.json), {st['warmup']} "
        f"warm-up pass, {st['reps']} timed repetitions per query; p50/p95 = {st['percentiles']}; "
        f"BM25 k={st['k']}, k1={st['k1']}, b={st['b']}, timed with snippets=False (D-003).",
        "",
        "## Summary",
        "",
    ]
    header = "| System | Index / prep time (s) | p50 (ms) | p95 (ms) | mean P@10 | mean recall@10 |"
    sep = "|---|---:|---:|---:|---:|---:|"
    if snip:
        header += " p50 / p95 with snippets (ms) |"
        sep += "---:|"
    lines += [header, sep]
    for name, label in (("bm25", "BM25"), ("grep", "grep")):
        r = s[name]
        row = (f"| {label} | {r['prep_s']:.3f} | {_ms(r['p50_ms'])} | {_ms(r['p95_ms'])} | "
               f"{r['mean_p_at_10']:.3f} | {r['mean_recall_at_10']:.3f} |")
        if snip:
            row += (f" {_ms(r['snippets_p50_ms'])} / {_ms(r['snippets_p95_ms'])} |"
                    if name == "bm25" else " n/a |")
        lines.append(row)
    lines += [
        "",
        "Index / prep time: BM25 = building the inverted index in memory from the raw files "
        "(load from disk not included); grep = listing the files (each query then rescans "
        "every file).",
        "",
        "## Per query",
        "",
        "| Query | Relevant | BM25 P@10 | BM25 R@10 | BM25 median (ms) | grep P@10 | grep R@10 "
        "| grep median (ms) |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for q in report["queries"]:
        b, g = q["bm25"], q["grep"]
        rel = ", ".join(str(x) for x in q["relevant"])
        lines.append(
            f"| {q['query']} | {rel} | {b['p_at_10']:.1f} | {b['recall_at_10']:.2f} | "
            f"{_ms(b['median_ms'])} | {g['p_at_10']:.1f} | {g['recall_at_10']:.2f} | "
            f"{_ms(g['median_ms'])} |"
        )
    lines += [
        "",
        "P@10 is relevant-in-top-10 / 10, so with 1 to 4 relevant books per query its maximum "
        "is 0.1 to 0.4; recall@10 is the more readable quality figure here.",
        "",
    ]
    return "\n".join(lines)


def write_reports(report: dict[str, Any], out: Path, command: str) -> tuple[Path, Path]:
    out.mkdir(parents=True, exist_ok=True)
    report = dict(report, command=command)
    json_path = out / "benchmark.json"
    md_path = out / "benchmark.md"
    json_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    md_path.write_text(render_markdown(report, command), encoding="utf-8")
    return md_path, json_path


# --------------------------------------------------------------------------- CLI


def add_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--raw", type=Path, default=DEFAULT_RAW,
                        help=f"directory of <id>.txt books (default: {DEFAULT_RAW})")
    parser.add_argument("--catalog", type=Path, default=DEFAULT_CATALOG,
                        help=f"id,title,author CSV (default: {DEFAULT_CATALOG})")
    parser.add_argument("--queries", type=Path, default=DEFAULT_QUERIES,
                        help=f"evaluation queries (default: {DEFAULT_QUERIES})")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT,
                        help=f"output directory for benchmark.md/json (default: {DEFAULT_OUT})")
    parser.add_argument("--warmup", type=int, default=1, help="untimed passes per query")
    parser.add_argument("--reps", type=int, default=5, help="timed repetitions per query (>= 1)")
    parser.add_argument("--snippet-reps", type=int, default=0,
                        help="also time BM25 with snippets, this many reps (0 = skip)")
    parser.add_argument("--max-queries", type=int, default=0,
                        help="only the first N queries (0 = all; for short trial runs)")


def run(args: argparse.Namespace) -> int:
    for path, what in ((args.raw, "raw directory"), (args.catalog, "catalog"),
                       (args.queries, "queries")):
        if not path.exists():
            print(f"bench: {what} not found: {path}", file=sys.stderr)
            return 1
    if args.reps < 1 or args.warmup < 0 or args.snippet_reps < 0:
        print("bench: need --reps >= 1, --warmup >= 0, --snippet-reps >= 0", file=sys.stderr)
        return 1
    queries = load_queries(args.queries)
    if args.max_queries > 0:
        queries = queries[: args.max_queries]

    def log(msg: str) -> None:
        print(msg, file=sys.stderr, flush=True)

    report = run_benchmark(args.raw, args.catalog, queries, warmup=args.warmup,
                           reps=args.reps, snippet_reps=args.snippet_reps, log=log)
    command = "python -m gutensearch " + shlex.join(sys.argv[1:] if sys.argv[1:2] == ["bench"]
                                                    else ["bench", *sys.argv[1:]])
    md, js = write_reports(report, args.out, command)
    for name in ("bm25", "grep"):
        r = report["systems"][name]
        print(f"{name}: prep {r['prep_s']:.3f} s, p50 {r['p50_ms']:.3f} ms, "
              f"p95 {r['p95_ms']:.3f} ms, P@10 {r['mean_p_at_10']:.3f}, "
              f"R@10 {r['mean_recall_at_10']:.3f}")
    print(f"wrote {md} and {js}")
    return 0
