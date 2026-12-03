"""Shared helpers for the ``sbplus`` agent skill's redaction filter tests.

The filter is exercised the way an agent actually uses it — as a
subprocess reading stdin and writing stdout — because that pipe *is* its
public interface, and because the script is copied out of this repository
by the skill installer and must therefore run standalone.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from typing import Any

from rich.console import Console

REPO_ROOT = Path(__file__).resolve().parents[2]
_SCRIPT = REPO_ROOT / "skills" / "sbplus" / "redact.py"
PROBLEM_BODY = {
    "type": "about:blank",
    "title": "Not Found",
    "status": 404,
    "detail": "Order not found.",
    "instance": "/b2b/api/v1/portfolios/1234567890/orders/9",
    "properties": {"messageKey": "ORDER_NOT_FOUND"},
}

TOKEN_ID = "3f2a9c1e-5b7d-4e0a-9c3b-1d2e3f4a5b6c"
EX_DATAERR = 65
EX_USAGE = 64
BOM = "\ufeff"
# The operator's exported identifiers are scrubbed wherever they appear,
# so a test that does not set them must not inherit them from the shell.
OPERATOR_IDENTIFIERS = ("SMARTBROKER_PORTFOLIO", "SMARTBROKER_ACCOUNT")
COLOURED_ERROR = (
    "No portfolio with id \x1b[1;36m12345678\x1b[0m found, request "
    f"\x1b[93m{TOKEN_ID}\x1b[0m.\n"
)


def coloured_json(payload: Any) -> str:
    """Print a document the way the CLI's Rich console does under FORCE_COLOR."""
    sink = io.StringIO()
    console = Console(file=sink, force_terminal=True, legacy_windows=False)
    console.print_json(json.dumps(payload))
    return sink.getvalue()


def _load_filter() -> Any:
    """Import the shipped filter by path — it lives outside the package."""
    spec = spec_from_file_location("sbplus_skill_redact", _SCRIPT)
    assert spec is not None and spec.loader is not None
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


redact_module: Any = _load_filter()


def run_filter(
    payload: str,
    *args: str,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    inherited = {
        name: setting
        for name, setting in os.environ.items()
        if name not in OPERATOR_IDENTIFIERS
    }
    # The payload goes in as bytes: a text-mode stdin would end its lines
    # with CRLF on Windows, and the filter counts and judges what it reads.
    finished = subprocess.run(
        [sys.executable, str(_SCRIPT), *args],
        input=payload.encode("utf-8"),
        capture_output=True,
        timeout=30,
        check=False,
        env={**inherited, **(env or {})},
    )
    # stdout stays byte-exact: the filter writes it as raw bytes, so a CRLF
    # there would be its own. Its stderr hint goes through a text stream,
    # which ends lines in CRLF on Windows.
    return subprocess.CompletedProcess(
        finished.args,
        finished.returncode,
        _decoded(finished.stdout),
        _decoded(finished.stderr).replace("\r\n", "\n"),
    )


def _decoded(captured: bytes) -> str:
    return captured.decode("utf-8", errors="replace")


def redact_json(payload: Any, *args: str) -> Any:
    result = run_filter(json.dumps(payload), *args)
    assert result.returncode == 0, f"stderr={result.stderr!r}"
    return json.loads(result.stdout)
