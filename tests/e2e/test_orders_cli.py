"""CLI E2E tests for the orders command group.

Covers:
- ``sbplus -o json orders list --portfolio <id> --state all`` → exit 0 and JSON matching stub
- ``sbplus -o json orders list`` with every server-side filter → exit 0 and JSON matching stub
- ``sbplus -o json orders get <order_id> --portfolio <id>`` → exit 0 and JSON matching stub
- ``sbplus -o json orders search <token> --portfolio <id>`` → exit 0 and JSON matching stub
- ``sbplus -o json orders calculate ...`` → exit 0 and JSON containing order data
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable

import pytest

from tests.e2e._stubs import (
    _ORDER_ID,
    _PORTFOLIO_ID,
    _POSITION_ISIN,
    stub_order_get,
    stub_orders_list_all,
)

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
    stub_order_get(seeded_wiremock, _PORTFOLIO_ID, str(_ORDER_ID))
    result = cli_runner(
        "-o", "json", "orders", "get", str(_ORDER_ID), "--portfolio", _PORTFOLIO_ID
    )
    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    data = json.loads(result.stdout)
    assert data["id"] == _ORDER_ID


@pytest.mark.e2e
def test_orders_search_json(cli_runner: CliRunner, seeded_wiremock: str) -> None:
    """``sbplus -o json orders search isin=<isin> --portfolio <id>`` returns matching orders.

    ``orders search`` runs ``iter_all`` with ``scope=ALL`` (GET .../orders/all),
    so the same stub as ``orders list --state all`` drives it end to end.
    """
    stub_orders_list_all(seeded_wiremock, _PORTFOLIO_ID)
    result = cli_runner(
        "-o",
        "json",
        "orders",
        "search",
        f"isin={_POSITION_ISIN}",
        "--portfolio",
        _PORTFOLIO_ID,
    )
    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    data = json.loads(result.stdout)
    assert data[0]["id"] == _ORDER_ID


@pytest.mark.e2e
def test_orders_list_server_filters_json(
    cli_runner: CliRunner, seeded_wiremock: str
) -> None:
    """``orders list`` accepts every server-side filter flag and returns the stubbed order.

    Exercises the full filter surface added to ``orders list`` — exit 0 proves
    each flag parses, plumbs into ``OrderListFilters``, and round-trips to the
    wire without crashing the CLI or the request builder.
    """
    stub_orders_list_all(seeded_wiremock, _PORTFOLIO_ID)
    result = cli_runner(
        "-o",
        "json",
        "orders",
        "list",
        "--portfolio",
        _PORTFOLIO_ID,
        "--state",
        "all",
        "--direction",
        "buy",
        "--order-states",
        "open",
        "--order-states",
        "executed",
        "--number",
        str(_ORDER_ID),
        "--isin",
        _POSITION_ISIN,
        "--exchange",
        "NAD",
        "--from",
        "2024-01-01",
        "--to",
        "2024-12-31",
        "--sort-direction",
        "asc",
        "--sort-columns",
        "creationDateTime",
        "--page-offset",
        "1",
        "--page-size",
        "50",
    )
    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    data = json.loads(result.stdout)
    assert data[0]["id"] == _ORDER_ID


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
