---
id: EXP-001
type: experiment
title: Full Gutenberg corpus download and first full index
date: '2026-12-11'
stage: wip
source: observed
confidence: medium
tags:
- area/corpus
- area/index
warrant: 'gs-corpus run 2026-12-11, log .harness/work/gs-corpus/download.log'
applies_when: using data/raw or data/index, benchmarking, or re-running the download
supersedes: []
---
# Full Gutenberg corpus download and first full index

## Hypothesis

The polite downloader (2 s delay) fetches >= 280 of the 381 catalog books without a block
(403/429/HTML) in about 15-20 min.

## Setup

`python -m gutensearch download` once, 1 CPU, 2026-12-11 12:21-12:41 CET; then
`python -m gutensearch index` (gs-index code at 33d7ad3), timed with `/usr/bin/time -v`.

## Results

- 380 / 381 books in `data/raw/`, none empty; 0 blocked; duration 1188 s (~19.8 min).
- Total size 247,224,346 bytes (237 MB on disk).
- Failures: 5001 (Relativity, Einstein): HTTP 404. Not retried; the catalog id is probably wrong.
- Uncertain ids checked: 136 = A Child's Garden of Verses (early PG file; a 5-line PG notice
  about improved edition #28722 survives at the top of the body), 8387 = Hunger (Hamsun): both correct.
- No book kept its Gutenberg header ("Release Date" absent from the first 2 KB of every file).
- Full index: 380 books, 206,240 terms, avgdl 52,907 tokens, 42 s wall, 414 MB max RSS,
  `data/index/index.json.gz` 5.9 MB.

## Conclusion

Hypothesis confirmed. The corpus is ready for gs-rank and gs-bench. `data/` is gitignored and
must never be committed. Possible catalog fix (owner/later task): replace 5001 with a valid id.
