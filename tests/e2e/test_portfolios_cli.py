"""CLI E2E tests for the portfolios command group.

Covers:
- ``sbplus -o json portfolios get <id>`` → exit 0 and JSON matching stub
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
    """``sbplus -o json portfolios get <id>`` returns the portfolio matching the stub."""
    result = cli_runner("-o", "json", "portfolios", "get", _PORTFOLIO_ID)
    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    data = json.loads(result.stdout)
    assert data["id"] == _PORTFOLIO_ID
