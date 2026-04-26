"""CLI smoke E2E flows exercised against a WireMock testcontainer.

Covers:
- ``sbplus portfolios list --output json`` → exit 0 and JSON matching stub
- ``sbplus orders calculate`` → exit 0 and JSON containing order data
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable

import pytest

from tests.e2e._stubs import _PORTFOLIO_ID

CliRunner = Callable[..., subprocess.CompletedProcess[str]]


@pytest.mark.e2e
def test_portfolios_list_json(cli_runner: CliRunner) -> None:
    """``sbplus -o json portfolios list`` returns portfolio matching the stub."""
    result = cli_runner("-o", "json", "portfolios", "list")
    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    data = json.loads(result.stdout)
    assert isinstance(data, list)
    assert len(data) == 1
    assert data[0]["id"] == _PORTFOLIO_ID


@pytest.mark.e2e
def test_orders_calculate_json(cli_runner: CliRunner) -> None:
    """``sbplus -o json orders calculate`` returns calculation response matching the stub."""
    result = cli_runner(
        "-o",
        "json",
        "orders",
        "calculate",
        "--portfolio",
        _PORTFOLIO_ID,
        "--isin",
        "US67066G1040",
        "--exchange",
        "NAD",
        "--direction",
        "BUY",
        "--units",
        "1.0",
    )
    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    data = json.loads(result.stdout)
    assert data["orderData"]["isin"] == "US67066G1040"
    assert data["orderData"]["transactionDirection"] == "BUY"
