"""Subcommand registry of ``python -m gutensearch``."""

from __future__ import annotations

import argparse
import importlib
import subprocess
import sys
import types
from pathlib import Path

import pytest

import gutensearch
from gutensearch.__main__ import COMMANDS, NOT_IMPLEMENTED_EXIT, main

EXPECTED = ["download", "index", "search", "serve", "bench"]
EXPECTED_MODULES = {
    "download": "download",
    "index": "index",
    "search": "cli",
    "serve": "web",
    "bench": "bench",
}
# A command whose module is guaranteed not to exist, independent of the real modules.
GHOST = "ghost"
GHOST_MODULE = "_gs_test_no_such_module"


def test_registry_is_fixed() -> None:
    assert list(COMMANDS) == EXPECTED


def test_registry_command_to_module_mapping() -> None:
    assert {name: module for name, (module, _) in COMMANDS.items()} == EXPECTED_MODULES


def test_help_lists_the_five_subcommands() -> None:
    proc = subprocess.run(
        [sys.executable, "-m", "gutensearch", "--help"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    for name in EXPECTED:
        assert name in proc.stdout


def test_missing_module_prints_not_implemented(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setitem(COMMANDS, GHOST, (GHOST_MODULE, "test command"))
    assert main([GHOST]) == NOT_IMPLEMENTED_EXIT
    assert f"{GHOST}: not implemented yet" in capsys.readouterr().err


def test_missing_module_exit_code_via_subprocess() -> None:
    code = (
        "import sys\n"
        "from gutensearch import __main__ as m\n"
        f"m.COMMANDS[{GHOST!r}] = ({GHOST_MODULE!r}, 'test command')\n"
        f"sys.exit(m.main([{GHOST!r}]))\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )
    assert proc.returncode == 2
    assert f"{GHOST}: not implemented yet" in proc.stderr


def test_import_error_inside_module_propagates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A ModuleNotFoundError raised inside an existing module is a bug, not 'not implemented'."""
    module = "_gs_test_broken"
    (tmp_path / f"{module}.py").write_text("import _gs_test_missing_dependency\n")
    monkeypatch.setattr(gutensearch, "__path__", [*gutensearch.__path__, str(tmp_path)])
    monkeypatch.setitem(COMMANDS, "broken", (module, "test command"))
    monkeypatch.delitem(sys.modules, f"gutensearch.{module}", raising=False)
    importlib.invalidate_caches()
    try:
        with pytest.raises(ModuleNotFoundError) as excinfo:
            main(["broken"])
    finally:
        sys.modules.pop(f"gutensearch.{module}", None)
    assert excinfo.value.name == "_gs_test_missing_dependency"


def test_registered_module_is_dispatched(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = types.ModuleType("gutensearch.bench")

    def add_arguments(parser: argparse.ArgumentParser) -> None:
        parser.add_argument("--n", type=int, default=1)

    def run(args: argparse.Namespace) -> int:
        return int(args.n)

    fake.add_arguments = add_arguments  # type: ignore[attr-defined]
    fake.run = run  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "gutensearch.bench", fake)
    assert main(["bench", "--n", "7"]) == 7
