---
id: D-001
type: decision
title: 'Tokenizer contract: normalisation, possessive cut, min_length=2'
date: '2026-12-11'
stage: wip
source: observed
confidence: medium
tags:
- area/index
- area/search
- area/ui
warrant: 'gs-tokenize tests: offsets property checked on all 6 fixture books'
applies_when: indexing, querying or highlighting text
supersedes: []
---
# Tokenizer contract: normalisation, possessive cut, min_length=2

## Context

gs-tokenize built `src/gutensearch/tokenizer.py`. Indexing, querying and snippet highlighting
all call it, so its settings must match everywhere or queries miss indexed terms.

## Decision

- API: `tokenize(text, *, stopwords=True, min_length=2)`, `tokenize_with_offsets(...)` ->
  `(term, start, end)` into the ORIGINAL text, `normalize(word)`, `STOPWORDS`, `DEFAULT_MIN_LENGTH`.
- Normalisation per span: casefold, NFKD, drop combining marks, drop non-alphanumerics
  ("don't" -> "dont", "Straße" -> "strasse").
- A trailing possessive 's / ’s is cut from both term and span ("Ahab's" -> "ahab", span "Ahab").
- Defaults drop single characters (min_length=2) and English + archaic stopwords (thee, thou, upon, shall...).

## Consequences

- gs-index, gs-rank, gs-cli, gs-web and gs-queries call the tokenizer with the defaults, never
  their own settings; a query made only of stopwords yields no terms and must be handled.
- Combining marks are only accepted inside a word for a fixed list of Unicode ranges (stdlib
  `re` has no `\p{M}`); a mark outside them splits the word (offsets stay correct).
