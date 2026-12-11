# Review gs-rank, round 1

Reviewer: `reviewer` subagent (fresh context). Verdict: **accept**.

## Blocking
None. Span remapping, window selection and hand-computed scores were checked and held.

## Suggestions (non-blocking)
- Snippet cost: each hit re-reads and tokenizes its whole book. On the real index (380 books), k=10 with snippets takes 0.62–1.70 s per query; with `snippets=False` it takes under 1 ms. gs-bench must time with `snippets=False` or report both numbers. gs-web should not assume interactive latency. A later optimisation is a regex prefilter that tokenizes only the neighbourhood of matches.
- `Hit` is frozen but cannot be hashed, because `spans` is a list (ranking.py:92). `tuple[tuple[int, int], ...]` would fix it.
- Graph: gs-corpus has a repeated `attempts` entry in the uncommitted graph diff. This is orchestrator bookkeeping, not a gs-rank defect.

## Checks
- Hand-computed BM25 values recomputed independently: 0.6951314180441133 and 0.9567714096509212 match.
- Ordering tests fail under b=0 or under swapped tf, so they really test something.
- Fuzzing, 20,000 random cases (`.harness/work/gs-rank-review/fuzz.py`): whitespace variants, Unicode normalisation (ß, ligatures, NFKD), possessives. 0 failures on these properties:
  - spans are in bounds, sorted and non-overlapping
  - every span normalises to a query term
  - the chosen window equals the brute-force best window
- The D-002 pipeline is respected: `strip_boilerplate(decode(bytes))`. An unreadable source gives an empty snippet, and a test covers it.
- Real index: Moby Dick, Pride and Prejudice and The Adventures of Sherlock Holmes rank first on their character-name queries, with 0 bad spans.
- Gate edits: none.

## Not verified
- ruff and mypy were not rerun by the reviewer (the gate log covers them).
- No executed mutation testing.
