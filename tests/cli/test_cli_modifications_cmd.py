"""Tests for the modifications CLI command."""

from typing import Any

from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._modifications_cmd import HISTORY_VIEW, PROPS_VIEW
from smartbroker_plus_sdk._cli._output import render_list
from smartbroker_plus_sdk._cli._output_format import OutputFormat
from smartbroker_plus_sdk._models._modifications import (
    ModificationCapabilities,
    ModificationHistoryEntry,
    ModificationProperties,
)
from smartbroker_plus_sdk._models._orders import Order
from smartbroker_plus_sdk._models._common import (
    AssetQuotation,
    InstrumentType,
    OrderDirection,
    OrderModel,
    OrderState,
    ValidityType,
)


def test_modifications_help(runner: Any) -> None:
    result = runner.invoke(app, ["modifications", "--help"])
    assert result.exit_code == 0
    for subcmd in ("properties", "history", "calculate", "modify"):
        assert subcmd in result.output


def test_modifications_properties_subcommand_exists(runner: Any) -> None:
    result = runner.invoke(app, ["modifications", "properties", "--help"])
    assert result.exit_code == 0
    assert "PORTFOLIO_ID" in result.output
    assert "ORDER_ID" in result.output


def test_modifications_history_subcommand_exists(runner: Any) -> None:
    result = runner.invoke(app, ["modifications", "history", "--help"])
    assert result.exit_code == 0
    assert "PORTFOLIO_ID" in result.output
    assert "ORDER_ID" in result.output


def test_modifications_calculate_subcommand_exists(runner: Any) -> None:
    result = runner.invoke(app, ["modifications", "calculate", "--help"])
    assert result.exit_code == 0
    assert "--payload" in result.output


def test_modifications_modify_subcommand_exists(runner: Any) -> None:
    result = runner.invoke(app, ["modifications", "modify", "--help"])
    assert result.exit_code == 0
    assert "--payload" in result.output
    assert "2FA" in result.output


def _make_order_stub() -> Order:
    return Order.model_validate(
        {
            "id": 1,
            "number": "ORD0001",
            "isin": "DE0001234567",
            "assetName": "Test",
            "assetQuotation": AssetQuotation.UNIT,
            "instrumentType": InstrumentType.SHARE,
            "direction": OrderDirection.BUY,
            "exchange": "XETRA",
            "units": 1.0,
            "model": OrderModel.MARKET,
            "status": OrderState.OPEN,
            "validityType": ValidityType.GOOD_FOR_THE_DAY,
            "isCancellable": False,
            "isModifiable": True,
            "creationDateTime": "2024-01-01T10:00:00Z",
            "tradeCurrency": "EUR",
        }
    )


def _make_props() -> ModificationProperties:
    caps = ModificationCapabilities.model_validate(
        {
            "canChangeModel": True,
            "canChangeLimit": False,
            "canChangeStopLimit": False,
            "canChangeTrailingStop": True,
            "canChangeValidity": True,
        }
    )
    return ModificationProperties.model_validate(
        {
            "orderData": _make_order_stub().model_dump(by_alias=True),
            "currentValues": {},
            "capabilities": caps.model_dump(by_alias=True),
        }
    )


def _render_wide(view: Any, rows: list[Any]) -> str:
    import smartbroker_plus_sdk._cli._output as _output_mod
    from io import StringIO

    from rich.console import Console

    buf = StringIO()
    orig = _output_mod._console
    _output_mod._console = Console(file=buf, width=300, no_color=True)
    try:
        cli_ctx = CliContext(output_format=OutputFormat.WIDE)
        render_list(cli_ctx, rows, total=len(rows), view=view)
        return buf.getvalue()
    finally:
        _output_mod._console = orig


def test_modifications_properties_wide_columns() -> None:
    output = _render_wide(PROPS_VIEW, [_make_props()])
    for header in ("Can Change Trailing Stop", "Can Change Validity Datetime"):
        assert header in output, f"Missing wide column header: {header!r}"


def test_modifications_properties_renamed_headers() -> None:
    output = _render_wide(PROPS_VIEW, [_make_props()])
    for header in (
        "Order ID",
        "Can Change Limit",
        "Can Change Stop Limit",
        "Can Change Model",
    ):
        assert header in output, f"Missing renamed header: {header!r}"
    for old in ("OrderID", "CanChangeLimit", "CanChangeStopLimit", "CanChangeModel"):
        assert old not in output, f"Old header still present: {old!r}"


def _make_history_entry() -> ModificationHistoryEntry:
    return ModificationHistoryEntry.model_validate(
        {
            "id": 10,
            "requestNumber": "REQ-001",
            "createdOn": "2024-01-01T10:00:00Z",
            "modifiedOn": "2024-01-01T11:00:00Z",
            "model": "LIMIT",
            "limit": 100.0,
            "stopLimit": 90.0,
            "validityType": "GOOD_FOR_THE_DAY",
        }
    )


def test_modifications_history_wide_columns() -> None:
    output = _render_wide(HISTORY_VIEW, [_make_history_entry()])
    for header in ("Model", "Limit", "Stop Limit", "Validity Type"):
        assert header in output, f"Missing wide column header: {header!r}"


def test_modifications_history_renamed_headers() -> None:
    output = _render_wide(HISTORY_VIEW, [_make_history_entry()])
    assert "Request Number" in output, "Missing renamed header: 'Request Number'"
    assert "RequestNumber" not in output, "Old header still present: 'RequestNumber'"
