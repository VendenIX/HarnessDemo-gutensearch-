# Review: gs-download (round 2)

Verdict: accept. The reviewer reran the gate: ruff ok, mypy ok, 23 passed.

## Blocking
- none

## To fix
- none

## Suggestions
- `download.py:47-52`: the marker must sit on one line, at column 0. A START marker wrapped onto two lines, or indented, keeps the whole header (probe confirmed). Allow leading whitespace and a multi-line marker, or count books with no marker in the manifest.
- `--limit -1` slices to `books[:-1]`. `--timeout <= 0` is not validated.
- A success entry merged from an earlier manifest is not checked against disk.

## Checked
- Fix 1, markers: PROJECT GUTENBERG is required, and in-book `***` lines are kept. CRLF, BOM and THE/THIS markers were probed.
- Fix 2, IncompleteRead: it is retried with backoff and then recorded as a failure, and the run continues. The 4, 2, 4, 2 sleep sequence was traced and is correct; no wait is under 2 s.
- Fix 3, HTML sniffing: BOM, `<head`, `<title`, plus negative cases.
- Fix 4, manifest: entries are merged across runs, and a corrupt manifest is ignored.
- Fix 5, catalog: 381 unique ids, no compilations, no 5740.
- No regressions: the 2 s delay is enforced, 403/429/HTML give exit 3, and tests make no network access.

## Gate edits found
- none

## Not verified
- Ids 136 and 8387 (no network).
- Siddhartha (2500): translation copyright outside the US (owner's call).
- Whether real files have wrapped or indented markers.
