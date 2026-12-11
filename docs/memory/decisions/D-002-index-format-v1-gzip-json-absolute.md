---
id: D-002
type: decision
title: 'Index format v1: gzip JSON, absolute paths, same text pipeline for snippets'
date: '2026-12-11'
stage: wip
source: observed
confidence: medium
tags:
- area/index
- area/search
- area/ui
warrant: 'gs-index tests (32) and review gs-index-1/2'
applies_when: loading the index, scoring, or building snippets from source texts
supersedes: []
---
# Index format v1: gzip JSON, absolute paths, same text pipeline for snippets

## Context

gs-index (`src/gutensearch/index.py`) is read by gs-rank, gs-cli, gs-web and gs-bench.

## Decision

- `data/index/index.json.gz`, gzip JSON with `FORMAT_VERSION=1`; `Index.load` raises only
  `IndexFormatError` (ValueError) on a wrong version or corrupt file.
- Internal doc id = position in `Index.docs` (catalog order); `Doc.id` is the Gutenberg id;
  postings `dict[term, list[(doc_id, tf)]]` sorted by doc id; `N`, `avgdl` properties.
- `Doc.path` is the absolute resolved source path: the index is not portable, rebuild it if
  `data/` moves (taste decision, session 3).
- Indexed text = `download.strip_boilerplate(download.decode(bytes))`, then tokenizer
  defaults (D-001). Books must be at `<raw_dir>/<id>.txt`.

## Consequences

Snippet/highlight code must apply the same `strip_boilerplate(decode(...))` before
`tokenize_with_offsets`, or offsets will not match what was indexed. Changing the on-disk
layout means bumping `FORMAT_VERSION`.
