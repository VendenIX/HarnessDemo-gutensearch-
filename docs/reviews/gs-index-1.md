# Review gs-index, round 1 (reviewer)

Verdict: changes. No blocking defect; success criteria met, claims verified.

## To fix
1. index.py:144-154 `Index.from_json`: structurally corrupt files raise KeyError/ValueError or load silently (missing docs/postings, doc without title, odd-length posting list, posting doc id >= N). Wrap in try/except (KeyError, TypeError, ValueError) -> IndexFormatError("corrupt index: ..."); reject doc ids >= N; add a test.
2. index.py:139,149: version and N checks use `!=`, so True / 1.0 / 0.0 / False pass. Require `type(x) is int`.
3. index.py:192-198: `build_index` duplicates `download.read_catalog` (download.py:83-94). Reuse it; keep or drop the `filename` override in a small helper.

## Suggestions
4. Doc.path absolute: index not portable; design choice, record in a decision note if kept.
5. run() does not catch ValueError from build_index (duplicate/bad id): traceback instead of exit 1.
6. Catalog with UTF-8 BOM fails (KeyError 'id'); same in download.read_catalog.
7. No test for the N-mismatch branch.

## Checked
Gate rerun (ruff, mypy, full pytest 66 passed); fixture lengths 98=20, 11=25, 2701=25 re-derived by hand; format-version error clear and tested; stdlib only; registry contract; __main__.py unchanged; real data 60 books: 59,913 terms, 9.85 s, 113 MB RSS, 1.0 MB file, load 0.14 s.
Probe: .harness/work/gs-index-review/probe.py
