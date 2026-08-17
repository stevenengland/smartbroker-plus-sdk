"""Tests for the portfolios CLI command."""

from io import StringIO
from typing import Any

from mockito import mock as mockito_mock
from mockito import when
from rich.console import Console
from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._output import render_list
from smartbroker_plus_sdk._cli._output_format import OutputFormat
import smartbroker_plus_sdk._cli._portfolios_cmd as portfolios_cmd_mod
from smartbroker_plus_sdk._cli._portfolios_cmd import PORTFOLIO_VIEW
from smartbroker_plus_sdk import Portfolio


class _FakeClient:
    def __init__(self, portfolios: Any) -> None:
        self.portfolios = portfolios


def _make_portfolio_with_accounts() -> Portfolio:
    return Portfolio.model_validate(
        {
            "id": "PF001",
            "firstName": "Max",
            "lastName": "Mustermann",
            "portfolioName": "Test Portfolio",
            "currency": "EUR",
            "portfolioType": "TRADING",
            "tradingAllowed": True,
            "accounts": [
                {"accountId": "CASH001", "iban": "DE00123", "accountCurrency": "EUR"}
            ],
            "securityAccounts": [{"accountNumber": "SEC001"}],
            "cryptoAccounts": [{"accountNumber": "CRY001"}],
        }
    )


def _make_portfolio_no_security_no_crypto() -> Portfolio:
    return Portfolio.model_validate(
        {
            "id": "PF002",
            "firstName": "Max",
            "lastName": "Mustermann",
            "portfolioName": "Cash Only Portfolio",
            "currency": "EUR",
            "portfolioType": "TRADING",
            "tradingAllowed": True,
            "accounts": [
                {"accountId": "CASH002", "iban": "DE00456", "accountCurrency": "EUR"}
            ],
        }
    )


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
    assert "--portfolio" in result.output


def test_portfolios_get_help_advertises_portfolio_env_var(runner: Any) -> None:
    result = runner.invoke(app, ["portfolios", "get", "--help"])
    assert result.exit_code == 0
    assert "SMARTBROKER_PORTFOLIO" in result.output


def test_portfolios_get_rejects_legacy_positional_argument(runner: Any) -> None:
    portfolio = _make_portfolio_with_accounts()
    when(portfolios_cmd_mod).make_client(...).thenReturn(_fake_client_for([portfolio]))

    result = runner.invoke(app, ["portfolios", "get", "PF001"])

    assert result.exit_code != 0


class TestPortfoliosGetPortfolioEnvSupport:
    def test_env_supplies_portfolio_when_flag_absent(
        self, runner: Any, monkeypatch: Any
    ) -> None:
        monkeypatch.setenv("SMARTBROKER_PORTFOLIO", "PF001")
        portfolio = _make_portfolio_with_accounts()
        when(portfolios_cmd_mod).make_client(...).thenReturn(
            _fake_client_for([portfolio])
        )

        result = runner.invoke(app, ["portfolios", "get"])

        assert result.exit_code == 0, result.output + result.stderr

    def test_explicit_flag_overrides_env(self, runner: Any, monkeypatch: Any) -> None:
        monkeypatch.setenv("SMARTBROKER_PORTFOLIO", "PFXXX")
        portfolio = _make_portfolio_with_accounts()
        when(portfolios_cmd_mod).make_client(...).thenReturn(
            _fake_client_for([portfolio])
        )

        result = runner.invoke(app, ["portfolios", "get", "--portfolio", "PF001"])

        assert result.exit_code == 0, result.output + result.stderr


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
    _output_mod._console = Console(
        file=buf, width=300, no_color=True, force_terminal=False, legacy_windows=False
    )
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


def _fake_client_for(portfolios: list[Portfolio]) -> _FakeClient:
    fake_portfolios = mockito_mock()
    when(fake_portfolios).get_portfolios().thenReturn(portfolios)
    return _FakeClient(fake_portfolios)


class TestPortfolioDetailView:
    def test_cash_account_id_printed_in_accounts_section(self, runner: Any) -> None:
        portfolio = _make_portfolio_with_accounts()
        when(portfolios_cmd_mod).make_client(...).thenReturn(
            _fake_client_for([portfolio])
        )

        result = runner.invoke(
            app, ["--output", "detail", "portfolios", "get", "--portfolio", "PF001"]
        )

        assert result.exit_code == 0
        assert "CASH001" in result.output

    def test_security_accounts_section_with_account_number(self, runner: Any) -> None:
        portfolio = _make_portfolio_with_accounts()
        when(portfolios_cmd_mod).make_client(...).thenReturn(
            _fake_client_for([portfolio])
        )

        result = runner.invoke(
            app, ["--output", "detail", "portfolios", "get", "--portfolio", "PF001"]
        )

        assert result.exit_code == 0
        assert "Security Accounts" in result.output
        assert "SEC001" in result.output

    def test_crypto_accounts_section_with_account_number(self, runner: Any) -> None:
        portfolio = _make_portfolio_with_accounts()
        when(portfolios_cmd_mod).make_client(...).thenReturn(
            _fake_client_for([portfolio])
        )

        result = runner.invoke(
            app, ["--output", "detail", "portfolios", "get", "--portfolio", "PF001"]
        )

        assert result.exit_code == 0
        assert "Crypto Accounts" in result.output
        assert "CRY001" in result.output

    def test_no_security_accounts_heading_when_empty(self, runner: Any) -> None:
        portfolio = _make_portfolio_no_security_no_crypto()
        when(portfolios_cmd_mod).make_client(...).thenReturn(
            _fake_client_for([portfolio])
        )

        result = runner.invoke(
            app,
            ["--output", "detail", "portfolios", "get", "--portfolio", "PF002"],
        )

        assert result.exit_code == 0
        assert "Security Accounts" not in result.output
        assert "Crypto Accounts" not in result.output

    def test_missing_portfolio_reports_identifier(self, runner: Any) -> None:
        portfolio = _make_portfolio_with_accounts()
        when(portfolios_cmd_mod).make_client(...).thenReturn(
            _fake_client_for([portfolio])
        )

        result = runner.invoke(app, ["portfolios", "get", "--portfolio", "PF999"])

        assert result.exit_code != 0
        assert "No portfolio with id PF999 found." in result.output
