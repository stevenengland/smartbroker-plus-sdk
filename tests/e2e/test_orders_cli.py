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
from pathlib import Path

import pytest

from ._stubs import (
    _DEPOT_BOOKING_ORDER_ID,
    _ORDER_ID,
    _PORTFOLIO_ID,
    _POSITION_ISIN,
    orders_page_with_depot_booking,
    stub_order_get,
    stub_order_get_by_internal_id,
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
def test_orders_list_wide_with_depot_booking(
    cli_runner: CliRunner, seeded_wiremock: str
) -> None:
    """A page holding a depot booking lists every order it carries.

    The vendor files custody movements into the order collection without an
    ``exchange``. Requiring the field cost the caller the whole page, which
    reached the user as exit code 9.
    """
    stub_orders_list_all(
        seeded_wiremock, _PORTFOLIO_ID, items=orders_page_with_depot_booking()
    )
    result = cli_runner(
        "-o",
        "wide",
        "orders",
        "list",
        "--portfolio",
        _PORTFOLIO_ID,
        "--state",
        "all",
        extra_env={"COLUMNS": "400"},
    )
    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    assert str(_ORDER_ID) in result.stdout
    assert str(_DEPOT_BOOKING_ORDER_ID) in result.stdout
    assert "None" not in result.stdout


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
def test_orders_get_by_id_json(cli_runner: CliRunner, seeded_wiremock: str) -> None:
    """``sbplus -o json orders get-by-id <internal_id>`` hits the byid path.

    The stub answers only ``/orders/byid/{internalId}``, so a request that
    went to the by-number endpoint instead would not match it.
    """
    stub_order_get_by_internal_id(seeded_wiremock, _PORTFOLIO_ID, _ORDER_ID)
    result = cli_runner(
        "-o",
        "json",
        "orders",
        "get-by-id",
        str(_ORDER_ID),
        "--portfolio",
        _PORTFOLIO_ID,
    )
    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    data = json.loads(result.stdout)
    assert data["id"] == _ORDER_ID
    assert data["isin"] == _POSITION_ISIN


@pytest.mark.e2e
def test_orders_get_by_id_table_output(
    cli_runner: CliRunner, seeded_wiremock: str
) -> None:
    """The default table rendering shows the looked-up order's own fields."""
    stub_order_get_by_internal_id(seeded_wiremock, _PORTFOLIO_ID, _ORDER_ID)
    result = cli_runner(
        "orders", "get-by-id", str(_ORDER_ID), "--portfolio", _PORTFOLIO_ID
    )
    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    assert _POSITION_ISIN in result.stdout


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


@pytest.mark.e2e
def test_orders_place_confirm_prompt_annotates_env_sourced_portfolio(
    cli_runner: CliRunner, tmp_path: Path
) -> None:
    """Env-sourced portfolio renders with ``[env: SMARTBROKER_PORTFOLIO]`` in the confirm prompt.

    Calc → file → place (no ``--yes``, non-TTY stdin from subprocess) →
    confirm helper echoes the summary then aborts. The portfolio line on
    that summary must surface the env source so a stale
    ``SMARTBROKER_PORTFOLIO`` can't route an order silently.
    """
    calc = cli_runner(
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
    assert calc.returncode == 0, f"stdout={calc.stdout!r}\nstderr={calc.stderr!r}"
    calc_path = tmp_path / "calc.json"
    calc_path.write_text(calc.stdout, encoding="utf-8")

    placed = cli_runner(
        "orders",
        "place",
        "--order-data-file",
        str(calc_path),
        "--2fa-token",
        "tok-e2e",
        extra_env={"SMARTBROKER_PORTFOLIO": _PORTFOLIO_ID},
    )

    output = placed.stdout + placed.stderr
    assert f"Portfolio: {_PORTFOLIO_ID}  [env: SMARTBROKER_PORTFOLIO]" in output, output
    assert "aborted by user" in output


@pytest.mark.e2e
def test_orders_place_confirm_prompt_omits_env_annotation_for_flag(
    cli_runner: CliRunner, tmp_path: Path
) -> None:
    """Flag-sourced portfolio renders without the env annotation."""
    calc = cli_runner(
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
    assert calc.returncode == 0, f"stdout={calc.stdout!r}\nstderr={calc.stderr!r}"
    calc_path = tmp_path / "calc.json"
    calc_path.write_text(calc.stdout, encoding="utf-8")

    placed = cli_runner(
        "orders",
        "place",
        "--portfolio",
        _PORTFOLIO_ID,
        "--order-data-file",
        str(calc_path),
        "--2fa-token",
        "tok-e2e",
    )

    output = placed.stdout + placed.stderr
    assert f"Portfolio: {_PORTFOLIO_ID}" in output, output
    assert "[env: SMARTBROKER_PORTFOLIO]" not in output
    assert "aborted by user" in output
