"""Tests for the tradeability CLI command."""

from typing import Any

import smartbroker_plus_sdk._cli._tradeability_cmd as tradeability_cmd_mod
from mockito import when
from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._output import render_list
from smartbroker_plus_sdk._cli._output_format import OutputFormat
from smartbroker_plus_sdk._cli._tradeability_cmd import TRADEABILITY_VIEW
from smartbroker_plus_sdk import Tradeability, TradeableExchanges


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
    _output_mod._console = Console(
        file=buf, width=300, no_color=True, force_terminal=False, legacy_windows=False
    )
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


class _CapturingTradeabilityResource:
    def __init__(self, tradeability: Tradeability) -> None:
        self._data = tradeability
        self.account_id: str | None = None
        self.portfolio_id: str | None = None

    def check_tradeability(
        self, *, portfolio_id: str, isin: str, account_id: str | None
    ) -> Tradeability:
        self.account_id = account_id
        self.portfolio_id = portfolio_id
        return self._data


class _CapturingClient:
    def __init__(self, tradeability: Tradeability) -> None:
        self.tradeability = _CapturingTradeabilityResource(tradeability)


class TestTradeabilityAccountEnvSupport:

    def test_env_supplies_account_when_flag_absent(
        self, runner: Any, monkeypatch: Any
    ) -> None:
        monkeypatch.setenv("SMARTBROKER_ACCOUNT", "ACC-ENV")
        client = _CapturingClient(_make_tradeability())
        when(tradeability_cmd_mod).make_client(...).thenReturn(client)

        result = runner.invoke(
            app,
            [
                "tradeability",
                "check",
                "--portfolio",
                "P1",
                "--isin",
                "US67066G1040",
            ],
        )

        assert result.exit_code == 0, result.output + result.stderr
        assert client.tradeability.account_id == "ACC-ENV"

    def test_explicit_flag_overrides_env(self, runner: Any, monkeypatch: Any) -> None:
        monkeypatch.setenv("SMARTBROKER_ACCOUNT", "ACC-ENV")
        client = _CapturingClient(_make_tradeability())
        when(tradeability_cmd_mod).make_client(...).thenReturn(client)

        result = runner.invoke(
            app,
            [
                "tradeability",
                "check",
                "--portfolio",
                "P1",
                "--isin",
                "US67066G1040",
                "--account",
                "ACC-FLAG",
            ],
        )

        assert result.exit_code == 0, result.output + result.stderr
        assert client.tradeability.account_id == "ACC-FLAG"


class TestTradeabilityPortfolioEnvSupport:
    def test_env_supplies_portfolio_when_flag_absent(
        self, runner: Any, monkeypatch: Any
    ) -> None:
        monkeypatch.setenv("SMARTBROKER_PORTFOLIO", "P-ENV")
        client = _CapturingClient(_make_tradeability())
        when(tradeability_cmd_mod).make_client(...).thenReturn(client)

        result = runner.invoke(
            app,
            ["tradeability", "check", "--isin", "US67066G1040"],
        )

        assert result.exit_code == 0, result.output + result.stderr
        assert client.tradeability.portfolio_id == "P-ENV"

    def test_explicit_flag_overrides_env(self, runner: Any, monkeypatch: Any) -> None:
        monkeypatch.setenv("SMARTBROKER_PORTFOLIO", "P-ENV")
        client = _CapturingClient(_make_tradeability())
        when(tradeability_cmd_mod).make_client(...).thenReturn(client)

        result = runner.invoke(
            app,
            [
                "tradeability",
                "check",
                "--portfolio",
                "P-FLAG",
                "--isin",
                "US67066G1040",
            ],
        )

        assert result.exit_code == 0, result.output + result.stderr
        assert client.tradeability.portfolio_id == "P-FLAG"

    def test_help_advertises_portfolio_env_var(self, runner: Any) -> None:
        result = runner.invoke(app, ["tradeability", "check", "--help"])

        assert result.exit_code == 0
        assert "SMARTBROKER_PORTFOLIO" in result.output
