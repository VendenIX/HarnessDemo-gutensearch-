# gutensearch

Stdlib-only mini search engine over ~300 Project Gutenberg books: tokenizer, on-disk
inverted index, BM25 ranking, a `search <query>` CLI, a single-page `http.server` UI and a
benchmark against a naive grep baseline. Runtime code uses the standard library only.

## Setup

The project env lives in `.harness/envs/gutensearch` (git-ignored), created with uv:

```bash
~/.local/bin/uv venv --python /usr/bin/python3 .harness/envs/gutensearch
~/.local/bin/uv pip install --python .harness/envs/gutensearch/bin/python -r requirements.txt
~/.local/bin/uv pip install --python .harness/envs/gutensearch/bin/python -e .
```

Install into that env only; pin dev tools in `requirements.txt`
(`uv pip freeze --python .harness/envs/gutensearch/bin/python`, project excluded).

Checks:

```bash
.harness/envs/gutensearch/bin/ruff check .
.harness/envs/gutensearch/bin/mypy src
.harness/envs/gutensearch/bin/python -m pytest -q
```

## Usage

```bash
.harness/envs/gutensearch/bin/python -m gutensearch --help
.harness/envs/gutensearch/bin/python -m gutensearch download   # fetch books into data/raw/
.harness/envs/gutensearch/bin/python -m gutensearch index      # build data/index/
.harness/envs/gutensearch/bin/python -m gutensearch search "white whale"
.harness/envs/gutensearch/bin/python -m gutensearch serve
.harness/envs/gutensearch/bin/python -m gutensearch bench
.harness/envs/gutensearch/bin/search "white whale"             # console script
```

Subcommands not implemented yet print `<command>: not implemented yet` and exit 2. Adding a
command means creating its module `src/gutensearch/<module>.py` with `add_arguments(parser)`
and `run(args) -> int`; `__main__.py` is never edited (see the package docstring). Command ->
module: `download` -> `download.py`, `index` -> `index.py`, `search` -> `cli.py`, `serve` ->
`web.py`, `bench` -> `bench.py`.
