"""gutensearch: a stdlib-only mini search engine over Project Gutenberg books.

Subcommand contract
-------------------
``python -m gutensearch <command>`` dispatches through the fixed registry in
``gutensearch.__main__`` (``COMMANDS``): ``download``, ``index``, ``search``,
``serve`` and ``bench``. Each name maps to a module ``gutensearch.<module>``:
``download`` -> ``download``, ``index`` -> ``index``, ``search`` -> ``cli``,
``serve`` -> ``web``, ``bench`` -> ``bench``. That module must expose::

    def add_arguments(parser: argparse.ArgumentParser) -> None: ...
    def run(args: argparse.Namespace) -> int: ...

Modules are imported lazily, only when their command runs. While a module does not
exist, the command prints "<command>: not implemented yet" to stderr and exits 2.

Later tasks only create their own module; they never edit ``__main__.py``.

Only the standard library may be imported from ``src/`` (enforced by
``tests/test_stdlib_only.py``).
"""

__version__ = "0.1.0"
