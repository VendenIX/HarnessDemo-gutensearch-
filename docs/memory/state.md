# State of HarnessDemo-gutensearch-

Updated 2026-12-11. Short on purpose (80 lines at most): details live in linked notes.

## In one sentence

Stdlib-only Python mini search engine over ~300 Gutenberg books (objective `search`). The scaffold is done: env, package skeleton with a subcommand registry, fixtures and the stdlib-only guard.

## Priority now

Objective `search`. Ready next: gs-tokenize and gs-download (they share no file), then gs-index, gs-corpus, gs-queries, gs-rank, gs-cli, gs-web, gs-bench.

## Contracts

- The subcommand registry in `src/gutensearch/__main__.py` is fixed and must never be edited. It maps download->download.py, index->index.py, search->cli.py, serve->web.py and bench->bench.py. Each module exposes `add_arguments(parser)` and `run(args) -> int`. The `search` console script is `gutensearch.cli:main` (gs-cli creates it).
- Test fixtures: `tests/fixtures/` (6 Gutenberg-style texts and catalog.csv), served by the conftest fixtures `fixtures_dir`, `catalog_rows`, `book_paths` and `raw_corpus`.

## Environment

The env `.harness/envs/gutensearch` (Python 3.14.4) is built and managed with uv only, never pip or conda: see [[P-001-system-python3-14-lacks-ensurepip-no]]. Gates use `.harness/envs/gutensearch/bin/{ruff,mypy,python -m pytest}`.
