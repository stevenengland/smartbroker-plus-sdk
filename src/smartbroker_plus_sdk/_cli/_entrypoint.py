"""Console-script entry point for the ``sbplus`` CLI.

This shim exists so ``pip install smartbroker-plus-sdk`` (without the ``[cli]``
extra) still gives a helpful error instead of a raw
``ModuleNotFoundError`` when the user runs ``sbplus``. It imports
nothing from Typer/Rich at module load time and only delegates to the
real Typer app once we know the optional dependencies are installed.
"""

from __future__ import annotations

import importlib
import sys
from importlib import util as importlib_util

_CLI_EXTRA_MODULES: tuple[str, ...] = ("typer", "rich")
_INSTALL_HINT = "pip install 'smartbroker-plus-sdk[cli]'"


def _missing_cli_modules() -> list[str]:
    return [
        name for name in _CLI_EXTRA_MODULES if importlib_util.find_spec(name) is None
    ]


def _print_missing_deps_message(missing: list[str]) -> None:
    joined = ", ".join(missing)
    sys.stderr.write(
        f"sbplus CLI dependencies are not installed (missing: {joined}).\n"
        f"Install them with:\n\n    {_INSTALL_HINT}\n",
    )


def main() -> None:
    """Entry point registered as the ``sbplus`` console script."""
    missing = _missing_cli_modules()
    if missing:
        _print_missing_deps_message(missing)
        sys.exit(1)

    app_module = importlib.import_module("smartbroker_plus_sdk._cli._app")
    app_module.run_cli()
