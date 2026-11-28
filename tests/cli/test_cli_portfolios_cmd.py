"""Tests for the portfolios CLI command."""

import json


from tests._fake_broker import (
    B2B,
    FakeBroker,
)
from tests._wire_shapes import (
    portfolio_json,
)
from tests.cli._harness import (
    Sbplus,
)

_PORTFOLIOS = f"{B2B}/portfolios"


def _portfolio_with_accounts() -> dict[str, object]:
    return portfolio_json(
        id="PF001",
        accounts=[
            {"accountId": "CASH001", "iban": "DE00123", "accountCurrency": "EUR"}
        ],
        securityAccounts=[{"accountNumber": "SEC001"}],
        cryptoAccounts=[{"accountNumber": "CRY001"}],
    )


def _portfolio_no_security_no_crypto() -> dict[str, object]:
    return portfolio_json(
        id="PF002",
        portfolioName="Cash Only Portfolio",
        accounts=[
            {"accountId": "CASH002", "iban": "DE00456", "accountCurrency": "EUR"}
        ],
    )


def _portfolio_wide() -> dict[str, object]:
    return portfolio_json(
        id="8904485001",
        portfolioName="Main Portfolio",
        value=10000.0,
        totalBuyingPower=5000.0,
        absChange=123.45,
        relChange=0.05,
        absChangeDay=10.0,
        relChangeDay=0.01,
    )


def test_portfolios_help(sbplus: Sbplus) -> None:
    result = sbplus("portfolios", "--help")
    assert result.exit_code == 0
    assert "list" in result.output
    assert "get" in result.output


def test_portfolios_list_subcommand_exists(sbplus: Sbplus) -> None:
    result = sbplus("portfolios", "list", "--help")
    assert result.exit_code == 0
    assert "List all portfolios" in result.output


def test_portfolios_get_subcommand_exists(sbplus: Sbplus) -> None:
    result = sbplus("portfolios", "get", "--help")
    assert result.exit_code == 0
    assert "--portfolio" in result.output


def test_portfolios_get_help_advertises_portfolio_env_var(sbplus: Sbplus) -> None:
    result = sbplus("portfolios", "get", "--help")
    assert result.exit_code == 0
    assert "SMARTBROKER_PORTFOLIO" in result.output


def test_portfolios_get_rejects_legacy_positional_argument(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    serve.on("GET", _PORTFOLIOS, json=[_portfolio_with_accounts()])

    result = sbplus("portfolios", "get", "PF001")

    assert result.exit_code == 2
    assert serve.requests == []


class TestPortfoliosList:
    def test_table_lists_the_standard_columns(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = serve.on("GET", _PORTFOLIOS, json=[_portfolio_with_accounts()])

        result = sbplus("-o", "table", "portfolios", "list")

        assert result.exit_code == 0, result.output
        assert route.hits == 1
        for header in ("ID", "Name", "Type", "Trading"):
            assert header in result.stdout
        assert "PF001" in result.stdout
        assert "Owner" not in result.stdout

    def test_json_is_the_wire_shape(self, sbplus: Sbplus, serve: FakeBroker) -> None:
        serve.on("GET", _PORTFOLIOS, json=[_portfolio_with_accounts()])

        result = sbplus("-o", "json", "portfolios", "list")

        assert result.exit_code == 0, result.output
        listed = json.loads(result.stdout)
        assert [entry["id"] for entry in listed] == ["PF001"]
        assert listed[0]["portfolioName"] == "Test Portfolio"


class TestPortfoliosGetPortfolioEnvSupport:
    def test_env_supplies_portfolio_when_flag_absent(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        serve.on("GET", _PORTFOLIOS, json=[_portfolio_with_accounts()])

        result = sbplus("portfolios", "get", env={"SMARTBROKER_PORTFOLIO": "PF001"})

        assert result.exit_code == 0, result.output

    def test_explicit_flag_overrides_env(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        serve.on("GET", _PORTFOLIOS, json=[_portfolio_with_accounts()])

        result = sbplus(
            "portfolios",
            "get",
            "--portfolio",
            "PF001",
            env={"SMARTBROKER_PORTFOLIO": "PFXXX"},
        )

        assert result.exit_code == 0, result.output


class TestPortfoliosWide:
    def _wide_output(self, sbplus: Sbplus, serve: FakeBroker) -> str:
        serve.on("GET", _PORTFOLIOS, json=[_portfolio_wide()])
        result = sbplus("-o", "wide", "portfolios", "list")
        assert result.exit_code == 0, result.output
        return result.stdout

    def test_portfolios_list_wide_new_columns(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        output = self._wide_output(sbplus, serve)
        for header in (
            "Owner",
            "Abs Change",
            "Rel Change",
            "Abs Change Day",
            "Rel Change Day",
        ):
            assert header in output, f"Missing wide column header: {header!r}"

    def test_portfolios_list_wide_owner_value(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        output = self._wide_output(sbplus, serve)
        assert "Max Mustermann" in output

    def test_portfolios_renamed_buying_power_header(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        output = self._wide_output(sbplus, serve)
        assert "Buying Power" in output, "Missing renamed header: 'Buying Power'"
        assert "BuyingPower" not in output, "Old header 'BuyingPower' still present"


class TestPortfolioDetailView:
    def _detail(self, sbplus: Sbplus, serve: FakeBroker, portfolio_id: str) -> str:
        serve.on(
            "GET",
            _PORTFOLIOS,
            json=[_portfolio_with_accounts(), _portfolio_no_security_no_crypto()],
        )
        result = sbplus(
            "--output", "detail", "portfolios", "get", "--portfolio", portfolio_id
        )
        assert result.exit_code == 0, result.output
        return result.stdout

    def test_cash_account_id_printed_in_accounts_section(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        assert "CASH001" in self._detail(sbplus, serve, "PF001")

    def test_security_accounts_section_with_account_number(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        output = self._detail(sbplus, serve, "PF001")
        assert "Security Accounts" in output
        assert "SEC001" in output

    def test_crypto_accounts_section_with_account_number(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        output = self._detail(sbplus, serve, "PF001")
        assert "Crypto Accounts" in output
        assert "CRY001" in output

    def test_no_security_accounts_heading_when_empty(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        output = self._detail(sbplus, serve, "PF002")
        assert "CASH002" in output
        assert "Security Accounts" not in output
        assert "Crypto Accounts" not in output

    def test_missing_portfolio_reports_identifier(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        serve.on("GET", _PORTFOLIOS, json=[_portfolio_with_accounts()])

        result = sbplus("portfolios", "get", "--portfolio", "PF999")

        assert result.exit_code == 3
        assert "No portfolio with id PF999 found." in result.output
