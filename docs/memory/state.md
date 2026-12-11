# State of HarnessDemo-gutensearch-

Updated 2026-12-11. Short on purpose (80 lines at most): details live in linked notes.

## In one sentence

Stdlib-only Python mini search engine over ~300 Gutenberg books (objective `search`). Done: scaffold, tokenizer, catalog and downloader, full corpus (380/381 books, 237 MB, see EXP-001), on-disk index (see D-002), 20 frozen evaluation queries (bench/queries.json), BM25 ranking with snippets (gutensearch.ranking, see D-003).

## Priority now

Objective `search`. Ready next: gs-cli, gs-web, gs-bench (all unblocked by gs-rank); low priority follow-up gs-index-hardening (gs-index review 2 leftovers).

## Contracts

- The subcommand registry in `src/gutensearch/__main__.py` is fixed and must never be edited. It maps download->download.py, index->index.py, search->cli.py, serve->web.py and bench->bench.py. Each module exposes `add_arguments(parser)` and `run(args) -> int`. The `search` console script is `gutensearch.cli:main` (gs-cli creates it).
- Test fixtures: `tests/fixtures/` (6 Gutenberg-style texts and catalog.csv), served by the conftest fixtures `fixtures_dir`, `catalog_rows`, `book_paths` and `raw_corpus`.

- Tokenizer: `gutensearch.tokenizer` with its defaults everywhere (index, query, highlight); see [[D-001-tokenizer-contract-normalisation-possessive-cut-min]].
- Index: `gutensearch.index` format v1 gzip JSON at `data/index/index.json.gz` (absolute source paths; rebuild with `python -m gutensearch index`); snippets must reuse `strip_boilerplate(decode(bytes))`: see [[D-002-index-format-v1-gzip-json-absolute]].
- Ranking: `gutensearch.ranking.search(index, query, k=10, *, snippets=True) -> list[Hit]`. Snippets cost about 0.1 s per hit, so bench times ranking with `snippets=False`. Titles are not indexed: see [[D-003-ranking-api-v1-hit-fields-deduplicated]].
- Evaluation labels `bench/queries.json` are frozen for this objective.
- Corpus: `data/catalog.csv` has only `id,title,author` (the fixture catalog has extra columns). `python -m gutensearch download` writes `data/raw/<id>.txt` (body between markers) and a cumulative `data/raw/manifest.json` (`successes`, `failures`, `blocked`); exit 3 = blocked (403/429/HTML), never work around it.

## Environment

The env `.harness/envs/gutensearch` (Python 3.14.4) is built and managed with uv only, never pip or conda: see [[P-001-system-python3-14-lacks-ensurepip-no]]. Gates use `.harness/envs/gutensearch/bin/{ruff,mypy,python -m pytest}`.
