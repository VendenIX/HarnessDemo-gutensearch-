# Review: gs-download (round 1)

Verdict: changes (no blocking defect). Gate rerun by the reviewer: ruff ok, mypy ok, 19 passed.

## Blocking
- none

## To fix
1. `src/gutensearch/download.py:44-45`: the START/END regexes match any `*** START OF … ***` / `*** END OF … ***` line, case-insensitive. An in-book line such as `*** End of chapter one ***` cuts the body short. Proof: `strip_boilerplate("*** START OF THE PROJECT GUTENBERG EBOOK X ***\nA\n*** End of chapter one ***\nB\n*** END OF THE PROJECT GUTENBERG EBOOK X ***\n")` returned `'A\n'`. Fix: require `PROJECT GUTENBERG` in the marker, and add a test.
2. `src/gutensearch/download.py:138-159`: `resp.read()` can raise `http.client.IncompleteRead`, an `HTTPException` that no handler catches. The whole run crashes and no manifest is written. Fix: turn it into a FetchError (or retry it like a 5xx), and add a test.

## Suggestions
- The catalog contains duplicate texts, which blurs precision@10. 100 (Complete Shakespeare) contains 1513–1540 and 1041. Poe Works 2147–2151 contain 1063, 1064, 1065 and 932. 205 contains 71. 2776 contains 7256. Remove the compilations.
- HTML sniffing misses a page that starts with a UTF-8 BOM. A bare `<head><title>` is not detected either.
- cp1252 bytes decode to C1 controls under the latin-1 fallback (acceptable per the brief).
- `--limit` overwrites manifest.json with only the subset, so earlier entries are lost. Merge with the existing manifest instead.

## Gate edits found
- none

## Not verified
- Gutenberg ids were checked from memory, not against the live catalog: 136 and 8387 are uncertain.
- 5740 (Tractatus) may be the German/English parallel edition, which would put German text in the index.
- Siddhartha (2500): translation copyright outside the US.
- Whether current files still carry an "End of the Project Gutenberg EBook…" line before the END marker.
