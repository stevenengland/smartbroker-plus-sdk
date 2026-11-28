"""Tests for the tradeability CLI command."""

import pytest

from tests._fake_broker import (
    FakeBroker,
)
from tests.cli._harness import (
    Sbplus,
)

_V2 = "/b2b/api/v2"
_ISIN = "US67066G1040"
_PORTFOLIO_SCOPED = f"{_V2}/portfolios/{{portfolio}}/tradeability/{{isin}}"
_ACCOUNT_SCOPED = (
    f"{_V2}/portfolios/{{portfolio}}/account/{{account}}/tradeability/{{isin}}"
)


def _tradeability_json() -> dict[str, object]:
    side = {"authorized": True, "tradeable": True, "exchanges": []}
    return {"tradeable": True, "buy": dict(side), "sell": dict(side)}


@pytest.fixture()
def serve(serve: FakeBroker) -> FakeBroker:
    """A logged-in sandbox credential answering both tradeability scopes."""
    serve.on("GET", _ACCOUNT_SCOPED, json=_tradeability_json())
    serve.on("GET", _PORTFOLIO_SCOPED, json=_tradeability_json())
    return serve


def _requested_paths(broker: FakeBroker) -> list[str]:
    return [request.url.path for request in broker.api_requests()]


def test_tradeability_help(sbplus: Sbplus) -> None:
    result = sbplus("tradeability", "--help")
    assert result.exit_code == 0
    assert "check" in result.output


def test_tradeability_check_subcommand_exists(sbplus: Sbplus) -> None:
    result = sbplus("tradeability", "check", "--help")
    assert result.exit_code == 0
    assert "--portfolio" in result.output
    assert "--isin" in result.output
    assert "--account" in result.output


def test_tradeability_wide_renamed_headers(sbplus: Sbplus, serve: FakeBroker) -> None:
    result = sbplus(
        "-o", "wide", "tradeability", "check", "--portfolio", "P1", "--isin", _ISIN
    )

    assert result.exit_code == 0, result.output
    output = result.stdout
    assert "Buy Auth" in output, "Missing renamed header: 'Buy Auth'"
    assert "Sell Auth" in output, "Missing renamed header: 'Sell Auth'"
    assert "BuyAuth" not in output, "Old header still present: 'BuyAuth'"
    assert "SellAuth" not in output, "Old header still present: 'SellAuth'"


class TestTradeabilityAccountEnvSupport:

    def test_env_supplies_account_when_flag_absent(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        result = sbplus(
            "tradeability",
            "check",
            "--portfolio",
            "P1",
            "--isin",
            _ISIN,
            env={"SMARTBROKER_ACCOUNT": "ACC-ENV"},
        )

        assert result.exit_code == 0, result.output
        assert _requested_paths(serve) == [
            f"{_V2}/portfolios/P1/account/ACC-ENV/tradeability/{_ISIN}"
        ]

    def test_explicit_flag_overrides_env(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        result = sbplus(
            "tradeability",
            "check",
            "--portfolio",
            "P1",
            "--isin",
            _ISIN,
            "--account",
            "ACC-FLAG",
            env={"SMARTBROKER_ACCOUNT": "ACC-ENV"},
        )

        assert result.exit_code == 0, result.output
        assert _requested_paths(serve) == [
            f"{_V2}/portfolios/P1/account/ACC-FLAG/tradeability/{_ISIN}"
        ]


class TestTradeabilityPortfolioEnvSupport:
    def test_env_supplies_portfolio_when_flag_absent(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        result = sbplus(
            "tradeability",
            "check",
            "--isin",
            _ISIN,
            env={"SMARTBROKER_PORTFOLIO": "P-ENV"},
        )

        assert result.exit_code == 0, result.output
        assert _requested_paths(serve) == [
            f"{_V2}/portfolios/P-ENV/tradeability/{_ISIN}"
        ]

    def test_explicit_flag_overrides_env(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        result = sbplus(
            "tradeability",
            "check",
            "--portfolio",
            "P-FLAG",
            "--isin",
            _ISIN,
            env={"SMARTBROKER_PORTFOLIO": "P-ENV"},
        )

        assert result.exit_code == 0, result.output
        assert _requested_paths(serve) == [
            f"{_V2}/portfolios/P-FLAG/tradeability/{_ISIN}"
        ]

    def test_help_advertises_portfolio_env_var(self, sbplus: Sbplus) -> None:
        result = sbplus("tradeability", "check", "--help")

        assert result.exit_code == 0
        assert "SMARTBROKER_PORTFOLIO" in result.output


def test_tradeability_detail_renders_both_sides(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    result = sbplus(
        "-o", "detail", "tradeability", "check", "--portfolio", "P1", "--isin", _ISIN
    )

    assert result.exit_code == 0, result.output
    assert "Tradeable: True" in result.stdout
    assert "Buy" in result.stdout
    assert "Sell" in result.stdout
    assert "Authorized: True" in result.stdout
