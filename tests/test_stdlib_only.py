"""Guard: src/ imports only the standard library and gutensearch itself.

Limitation: dynamic imports (importlib, ``__import__``) are not detected.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent / "src"
ALLOWED = set(sys.stdlib_module_names) | {"gutensearch", "__future__"}


def foreign_imports(path: Path, root: Path = SRC) -> list[str]:
    """Absolute imports in ``path`` whose top-level name is neither stdlib nor gutensearch."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    bad: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names = [node.module]
        else:
            continue  # relative imports stay inside the package
        bad += [
            f"{path.relative_to(root).as_posix()}:{node.lineno}: {name}"
            for name in names
            if name.split(".")[0] not in ALLOWED
        ]
    return bad


def test_src_has_python_files() -> None:
    assert list(SRC.rglob("*.py"))


def test_src_imports_only_stdlib() -> None:
    bad = [b for p in sorted(SRC.rglob("*.py")) for b in foreign_imports(p)]
    assert not bad, "non-stdlib imports in src/:\n" + "\n".join(bad)


def test_guard_detects_foreign_import(tmp_path: Path) -> None:
    probe = tmp_path / "probe.py"
    probe.write_text(
        "import os\nimport numpy as np\nfrom requests import get\n"
        "from gutensearch import x\nfrom . import y\nimport xml.etree.ElementTree\n"
    )
    assert foreign_imports(probe, tmp_path) == ["probe.py:2: numpy", "probe.py:3: requests"]
