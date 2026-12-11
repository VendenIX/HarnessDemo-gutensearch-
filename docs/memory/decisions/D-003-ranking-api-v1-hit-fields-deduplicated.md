---
id: D-003
type: decision
title: 'Ranking API v1: Hit fields, deduplicated query terms, snippet rules'
date: '2026-12-11'
stage: wip
source: observed
confidence: medium
tags:
- area/search
- area/ui
- area/bench
warrant: 'gs-rank tests (26) and review docs/reviews/gs-rank-1.md'
applies_when: calling gutensearch.ranking.search from the CLI, web UI or benchmark
supersedes: []
---
# Ranking API v1: Hit fields, deduplicated query terms, snippet rules

## Context

gs-cli, gs-web and gs-bench all consume `gutensearch.ranking`, so its API (task gs-rank) is a contract.

## Decision

- `search(index, query, k=10, *, k1=1.2, b=0.75, snippets=True, window=30) -> list[Hit]`.
- BM25 uses idf = ln(1 + (N - df + 0.5) / (df + 0.5)).
- `Hit` is a frozen dataclass with these fields:
  - `doc_id` (internal)
  - `book_id` (Gutenberg id)
  - `title`, `author`, `score`
  - `snippet` (plain text)
  - `spans: list[tuple[int, int]]`: offsets into `snippet`, sorted and non-overlapping
- Query terms are deduplicated: "whale whale" scores the same as "whale".
- These all return []: an empty query, a query of only stopwords or punctuation, unknown terms, `k<=0`, an empty index.
- Snippet rules:
  - It is the densest 30-word window, starting on a match.
  - Whitespace is collapsed.
  - It starts with "… " or ends with " …" when the text is cut.
  - With no match, it is the first 30 words.
  - An unreadable source gives `snippet=""` and `spans=[]`.
- Rendering (ANSI, HTML) is left to callers. gs-web must HTML-escape the text piece by piece around the spans.

## Consequences

- Snippets cost about 0.1 s per hit, because each hit's whole book is reread and tokenized. k=10 takes 0.6–1.7 s per query, while ranking alone takes under 1 ms. gs-bench must time with `snippets=False`, or report both numbers.
- `Hit` cannot be hashed, because `spans` is a list. Do not put hits in sets.
- Titles are not indexed: "pride prejudice" does not put Pride and Prejudice in the top 5. This is a possible weakness on the bench queries. Boosting titles would change the index format and needs an orchestrator or owner decision.
