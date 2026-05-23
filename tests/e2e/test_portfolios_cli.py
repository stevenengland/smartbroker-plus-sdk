"""CLI E2E tests for the portfolios command group.

Covers:
- ``sbplus -o json portfolios get --portfolio <id>`` → exit 0 and JSON matching stub
- ``sbplus portfolios get --portfolio <id>`` for an unknown ID → non-zero,
  not-found message naming the ID
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable

import pytest

from tests.e2e._stubs import _PORTFOLIO_ID

CliRunner = Callable[..., subprocess.CompletedProcess[str]]


@pytest.mark.e2e
def test_portfolios_get_json(cli_runner: CliRunner) -> None:
    """``sbplus -o json portfolios get --portfolio <id>`` returns the portfolio matching the stub."""
    result = cli_runner("-o", "json", "portfolios", "get", "--portfolio", _PORTFOLIO_ID)
    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    data = json.loads(result.stdout)
    assert data["id"] == _PORTFOLIO_ID


@pytest.mark.e2e
def test_portfolios_get_unknown_id_reports_identifier(cli_runner: CliRunner) -> None:
    """``portfolios get`` with an unknown ID exits non-zero and names the ID.

    Verifies the identifier-named not-found message end to end: the CLI matches
    the requested ID against the live portfolios list, finds none, and raises
    ``NotFoundError`` carrying the queried ID.
    """
    unknown_id = "0000000000"
    result = cli_runner("portfolios", "get", "--portfolio", unknown_id)
    assert result.returncode != 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    assert unknown_id in result.stderr


@pytest.mark.e2e
def test_portfolios_get_resolves_portfolio_from_env(cli_runner: CliRunner) -> None:
    """``SMARTBROKER_PORTFOLIO`` supplies the portfolio when ``--portfolio`` is absent."""
    result = cli_runner(
        "-o",
        "json",
        "portfolios",
        "get",
        extra_env={"SMARTBROKER_PORTFOLIO": _PORTFOLIO_ID},
    )
    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    data = json.loads(result.stdout)
    assert data["id"] == _PORTFOLIO_ID
