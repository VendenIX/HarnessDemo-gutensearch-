# State of HarnessDemo-gutensearch-

Updated 2026-12-11. Short on purpose (80 lines at most): details live in linked notes.

## In one sentence

Stdlib-only Python mini search engine over ~300 Gutenberg books (objective `search`). Done: scaffold (env, registry, fixtures, stdlib-only guard), tokenizer, catalog (381 books) and polite downloader.

## Priority now

Objective `search`. Ready next: gs-index, gs-corpus (full download, ~13 min at 2 s/book), gs-queries; then gs-rank, gs-cli, gs-web, gs-bench.

## Contracts

- The subcommand registry in `src/gutensearch/__main__.py` is fixed and must never be edited. It maps download->download.py, index->index.py, search->cli.py, serve->web.py and bench->bench.py. Each module exposes `add_arguments(parser)` and `run(args) -> int`. The `search` console script is `gutensearch.cli:main` (gs-cli creates it).
- Test fixtures: `tests/fixtures/` (6 Gutenberg-style texts and catalog.csv), served by the conftest fixtures `fixtures_dir`, `catalog_rows`, `book_paths` and `raw_corpus`.

- Tokenizer: `gutensearch.tokenizer` with its defaults everywhere (index, query, highlight); see [[D-001-tokenizer-contract-normalisation-possessive-cut-min]].
- Corpus: `data/catalog.csv` has only `id,title,author` (the fixture catalog has extra columns). `python -m gutensearch download` writes `data/raw/<id>.txt` (body between markers) and a cumulative `data/raw/manifest.json` (`successes`, `failures`, `blocked`); exit 3 = blocked (403/429/HTML), never work around it.

## Environment

The env `.harness/envs/gutensearch` (Python 3.14.4) is built and managed with uv only, never pip or conda: see [[P-001-system-python3-14-lacks-ensurepip-no]]. Gates use `.harness/envs/gutensearch/bin/{ruff,mypy,python -m pytest}`.
