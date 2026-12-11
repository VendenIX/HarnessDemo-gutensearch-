# Review: gs-scaffold, round 1

Verdict: changes

## Blocking
- src/gutensearch/__main__.py:16-22: the registry maps `search` -> `gutensearch.search` and `serve` -> `gutensearch.serve`. In the graph, gs-cli owns `src/gutensearch/cli.py` ("registry key `search` maps to module cli") and gs-web owns `src/gutensearch/web.py` ("registry module `serve`"). Since `__main__.py` must never be edited, those two commands would stay "not implemented yet" for good. Fix: `"search": ("cli", ...)`, `"serve": ("web", ...)`, plus a test that pins the command->module mapping.

## Suggestions
- tests/test_main.py `_missing_command()` skips once every module exists. Monkeypatch `COMMANDS` with a key that points to a module that does not exist, so the exit-2 tests keep running.
- No test covers the case of a missing subcommand module vs a ModuleNotFoundError raised inside a module (`_load`, `exc.name == name`). The behaviour was checked by hand and works.
- `-h search` prints "not implemented" instead of help (harmless).
- The guard misses dynamic imports (importlib/__import__); say so in its docstring.

## Checked
- Env: Python 3.14.4, ignored by git.
- Pins: identical to `uv pip freeze` minus the project.
- `--help` lists the five commands; exit code 2 on a missing module.
- ruff, mypy and pytest: all passed (8 tests).
- Guard probe: foreign imports flagged, including inside try, inside a function and under TYPE_CHECKING. Stdlib and relative imports pass.
- Dispatch: a fake module is dispatched; a ModuleNotFoundError raised inside a module propagates.
