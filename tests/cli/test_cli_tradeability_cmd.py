"""Tests for the tradeability CLI command."""

from typing import Any

from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._output import render_list
from smartbroker_plus_sdk._cli._output_format import OutputFormat
from smartbroker_plus_sdk._cli._tradeability_cmd import TRADEABILITY_VIEW
from smartbroker_plus_sdk._models._tradeability import Tradeability, TradeableExchanges


def test_tradeability_help(runner: Any) -> None:
    result = runner.invoke(app, ["tradeability", "--help"])
    assert result.exit_code == 0
    assert "check" in result.output


def test_tradeability_check_subcommand_exists(runner: Any) -> None:
    result = runner.invoke(app, ["tradeability", "check", "--help"])
    assert result.exit_code == 0
    assert "--portfolio" in result.output
    assert "--isin" in result.output
    assert "--account" in result.output


def _make_tradeability() -> Tradeability:
    side = TradeableExchanges.model_validate(
        {"authorized": True, "tradeable": True, "exchanges": []}
    )
    return Tradeability.model_validate(
        {
            "tradeable": True,
            "buy": side.model_dump(by_alias=True),
            "sell": side.model_dump(by_alias=True),
        }
    )


def _wide_tradeability_output() -> str:
    import smartbroker_plus_sdk._cli._output as _output_mod
    from io import StringIO

    from rich.console import Console

    buf = StringIO()
    orig = _output_mod._console
    _output_mod._console = Console(file=buf, width=300, no_color=True)
    try:
        cli_ctx = CliContext(output_format=OutputFormat.WIDE)
        render_list(cli_ctx, [_make_tradeability()], total=1, view=TRADEABILITY_VIEW)
        return buf.getvalue()
    finally:
        _output_mod._console = orig


def test_tradeability_wide_renamed_headers() -> None:
    output = _wide_tradeability_output()
    assert "Buy Auth" in output, "Missing renamed header: 'Buy Auth'"
    assert "Sell Auth" in output, "Missing renamed header: 'Sell Auth'"
    assert "BuyAuth" not in output, "Old header still present: 'BuyAuth'"
    assert "SellAuth" not in output, "Old header still present: 'SellAuth'"
