# Review gs-index, round 2 (reviewer, last round)

Verdict: changes. No blocking defect. Round-1 fixes 1, 2, 3, 5, 7 verified real; tests not weakened; full pytest 88 passed.

## To fix (moved to follow-up gs-index-hardening)
1. index.py:197 `Index.load`: truncated gzip (EOFError) and corrupt deflate (zlib.error) escape IndexFormatError.
2. index.py:254 `run()`: a short catalog row (`7,OnlyTitle`) gives AttributeError traceback via download.read_catalog `.strip()` on None (download.py:93); proper fix in read_catalog.

## Suggestions
3. Loaded index does not check postings strictly increasing by doc id, tf >= 1, length >= 0.
4. run() catches KeyError around the whole build_index; narrow it to the catalog read.
5. tests/test_index.py:80 test name `test_id_only_catalog_and_stripped_bodies` outdated.
6. Minor: deep-JSON RecursionError (ignore), stored avgdl ignored on load (document), N=0 message "0..-1".

Probe: .harness/work/gs-index-review2/p.py
