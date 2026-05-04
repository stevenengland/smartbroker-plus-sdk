"""Tests for the portfolios CLI command."""

from io import StringIO
from typing import Any

from rich.console import Console
from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._output import render_list
from smartbroker_plus_sdk._cli._output_format import OutputFormat
from smartbroker_plus_sdk._cli._portfolios_cmd import PORTFOLIO_VIEW
from smartbroker_plus_sdk._models._portfolios import Portfolio


def test_portfolios_help(runner: Any) -> None:
    result = runner.invoke(app, ["portfolios", "--help"])
    assert result.exit_code == 0
    assert "list" in result.output
    assert "get" in result.output


def test_portfolios_list_subcommand_exists(runner: Any) -> None:
    result = runner.invoke(app, ["portfolios", "list", "--help"])
    assert result.exit_code == 0
    assert "List all portfolios" in result.output


def test_portfolios_get_subcommand_exists(runner: Any) -> None:
    result = runner.invoke(app, ["portfolios", "get", "--help"])
    assert result.exit_code == 0
    assert "PORTFOLIO_ID" in result.output


def _make_portfolio_wide() -> Portfolio:
    return Portfolio.model_validate(
        {
            "id": "8904485001",
            "firstName": "Max",
            "lastName": "Mustermann",
            "portfolioName": "Main Portfolio",
            "currency": "EUR",
            "portfolioType": "TRADING",
            "tradingAllowed": True,
            "value": 10000.0,
            "totalBuyingPower": 5000.0,
            "absChange": 123.45,
            "relChange": 0.05,
            "absChangeDay": 10.0,
            "relChangeDay": 0.01,
        }
    )


def _wide_portfolios_output() -> str:
    import smartbroker_plus_sdk._cli._output as _output_mod

    buf = StringIO()
    orig = _output_mod._console
    _output_mod._console = Console(file=buf, width=300, no_color=True)
    try:
        cli_ctx = CliContext(output_format=OutputFormat.WIDE)
        render_list(cli_ctx, [_make_portfolio_wide()], total=1, view=PORTFOLIO_VIEW)
        return buf.getvalue()
    finally:
        _output_mod._console = orig


def test_portfolios_list_wide_new_columns() -> None:
    output = _wide_portfolios_output()
    for header in (
        "Owner",
        "Abs Change",
        "Rel Change",
        "Abs Change Day",
        "Rel Change Day",
    ):
        assert header in output, f"Missing wide column header: {header!r}"


def test_portfolios_list_wide_owner_value() -> None:
    output = _wide_portfolios_output()
    assert "Max Mustermann" in output


def test_portfolios_renamed_buying_power_header() -> None:
    output = _wide_portfolios_output()
    assert "Buying Power" in output, "Missing renamed header: 'Buying Power'"
    assert "BuyingPower" not in output, "Old header 'BuyingPower' still present"
