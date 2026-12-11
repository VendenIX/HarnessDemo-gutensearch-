---
id: EXP-002
type: experiment
title: Benchmark BM25 vs naive grep baseline on full corpus
date: '2026-12-11'
stage: wip
source: observed
confidence: medium
tags:
- area/bench
- area/search
warrant: 'gs-bench run 2026-12-11, reports/benchmark.json'
applies_when: comparing ranking changes, reading reports/benchmark.md, or re-running the benchmark
supersedes: []
---
# Benchmark BM25 vs naive grep baseline on full corpus

## Hypothesis

(Fixed before the run.) On the full corpus (380 books) and the 20 frozen queries of
`bench/queries.json`, BM25 (`gutensearch.ranking.search`, k=10, k1=1.2, b=0.75,
snippets=False) beats the naive grep baseline on (a) p50 query latency and (b) mean P@10.

## Setup

- Baseline (`gutensearch.baseline`): no index; per query, read and decode every
  `data/raw/*.txt`, count case-insensitive whole-word occurrences of each distinct
  whitespace-separated query term (no stopword removal), score = total count, rank by score
  desc then book id asc, books with score 0 dropped. "Preparation" = listing the files.
- BM25: index built in memory from data/raw + data/catalog.csv (timed, not saved), then
  queried with snippets=False (D-003). Snippet latency (snippets=True) reported as an extra.
- Latency: 1 warm-up pass + 5 repetitions per query; p50/p95 over all 100 samples with
  `statistics.quantiles(n=100, method="inclusive")`.
- Quality: P@10 = relevant in top 10 / 10; recall@10 = relevant in top 10 / |relevant|.
- One process, one core. Labels frozen; never edited after seeing results.
- Decision rule: (a) holds if p50(BM25) < p50(grep); (b) holds if mean P@10(BM25) >
  mean P@10(grep). Each part recorded as confirmed or refuted, whatever the outcome.

## Results


## Conclusion

