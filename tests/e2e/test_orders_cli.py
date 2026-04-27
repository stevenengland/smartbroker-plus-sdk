"""CLI E2E tests for the orders command group.

Covers:
- ``sbplus -o json orders list --portfolio <id> --state all`` → exit 0 and JSON matching stub
- ``sbplus -o json orders get <order_id> --portfolio <id>`` → exit 0 and JSON matching stub
- ``sbplus -o json orders calculate ...`` → exit 0 and JSON containing order data
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable

import pytest

from tests.e2e._stubs import _ORDER_ID, _PORTFOLIO_ID, stub_orders_list_all

CliRunner = Callable[..., subprocess.CompletedProcess[str]]


@pytest.mark.e2e
def test_orders_list_json(cli_runner: CliRunner, seeded_wiremock: str) -> None:
    """``sbplus -o json orders list --portfolio <id> --state all`` returns orders matching stub."""
    stub_orders_list_all(seeded_wiremock, _PORTFOLIO_ID)
    result = cli_runner(
        "-o", "json", "orders", "list", "--portfolio", _PORTFOLIO_ID, "--state", "all"
    )
    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    data = json.loads(result.stdout)
    assert data[0]["id"] == _ORDER_ID


@pytest.mark.e2e
def test_orders_get_json(cli_runner: CliRunner, seeded_wiremock: str) -> None:
    """``sbplus -o json orders get <order_id> --portfolio <id>`` returns the order matching stub."""
    stub_orders_list_all(seeded_wiremock, _PORTFOLIO_ID)
    result = cli_runner(
        "-o", "json", "orders", "get", str(_ORDER_ID), "--portfolio", _PORTFOLIO_ID
    )
    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    data = json.loads(result.stdout)
    assert data["id"] == _ORDER_ID


@pytest.mark.e2e
def test_orders_calculate_json(cli_runner: CliRunner) -> None:
    """``sbplus -o json orders calculate ...`` returns calculation response matching stub."""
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
