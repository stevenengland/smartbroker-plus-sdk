"""Tests for the positions CLI command."""

import logging

import pytest

from tests._fake_broker import (
    B2B,
    FakeBroker,
    Route,
)
from tests.cli._harness import (
    Sbplus,
)
from tests.cli._helptext import (
    unwrapped,
)

_PORTFOLIO_ID = "8904485001"
_ACCOUNT_NUMBER = "DE0099999999"
_POSITION_ISIN = "US67066G1040"
_POSITIONS = f"{B2B}/portfolios/{{portfolio}}/positions"
_ACCOUNT_POSITIONS = f"{B2B}/portfolios/{{portfolio}}/account/{{account}}/positions"
_RETRY_LOGGER = "smartbroker_plus_sdk._transport._http_transport"
_RETRY_EXHAUSTED_EXIT = 7
_NOT_FOUND_EXIT = 3
_USAGE_EXIT = 2


def _position_json(isin: str = _POSITION_ISIN) -> dict[str, object]:
    return {
        "isin": isin,
        "assetName": "NVIDIA Corp.",
        "assetQuotation": "UNIT",
        "instrumentType": "SHARE",
        "custodyCountry": "DE",
        "currency": "USD",
        "units": 10.0,
    }


def _positions_json(isin: str = _POSITION_ISIN) -> dict[str, object]:
    return {"items": [_position_json(isin)], "size": 1, "total": 1}


def _position_wide_json() -> dict[str, object]:
    return {
        "isin": "US0231351067",
        "assetName": "Amazon.com Inc.",
        "assetShortCode": "AMZN",
        "assetQuotation": "UNIT",
        "instrumentType": "SHARE",
        "custodyCountry": "DE",
        "currency": "USD",
        "units": 3.0,
        "marketValue": 550.25,
        "profitLossAbs": 45.1,
        "profitLossRel": 0.089,
    }


def _paths(route: Route) -> list[str]:
    return [request.url.path for request in route.requests]


def _page_sizes(route: Route) -> list[str]:
    return [request.url.params["pageSize"] for request in route.requests]


def test_positions_help(sbplus: Sbplus) -> None:
    result = sbplus("positions", "--help")
    assert result.exit_code == 0
    assert "list" in result.output
    assert "get" in result.output


def test_positions_list_subcommand_exists(sbplus: Sbplus) -> None:
    result = sbplus("positions", "list", "--help")
    assert result.exit_code == 0
    assert "--portfolio" in result.output
    assert "--account" in result.output


def test_positions_list_help_advertises_env_vars(sbplus: Sbplus) -> None:
    result = sbplus("positions", "list", "--help")
    assert result.exit_code == 0
    assert "SMARTBROKER_ACCOUNT" in result.output
    assert "SMARTBROKER_PAGE_SIZE" in result.output


def test_positions_list_account_option_cites_model_fields(sbplus: Sbplus) -> None:
    result = sbplus("positions", "list", "--help")

    assert result.exit_code == 0
    helptext = unwrapped(result.output)
    assert "Portfolio.security_accounts[].accountNumber" in helptext
    assert "Portfolio.crypto_accounts[].accountNumber" in helptext


def test_positions_get_subcommand_exists(sbplus: Sbplus) -> None:
    result = sbplus("positions", "get", "--help")
    assert result.exit_code == 0
    assert "ISIN" in result.output
    assert "--portfolio" in result.output


def test_positions_for_account_subcommand_exists(sbplus: Sbplus) -> None:
    result = sbplus("positions", "for-account", "--help")
    assert result.exit_code == 0
    assert "--portfolio" in result.output


def test_positions_for_account_help_advertises_portfolio_env_var(
    sbplus: Sbplus,
) -> None:
    result = sbplus("positions", "for-account", "--help")
    assert result.exit_code == 0
    assert "SMARTBROKER_PORTFOLIO" in result.output


def test_positions_for_account_rejects_legacy_portfolio_id_flag(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    result = sbplus(
        "positions", "for-account", _ACCOUNT_NUMBER, "--portfolio-id", _PORTFOLIO_ID
    )

    assert result.exit_code == _USAGE_EXIT
    assert serve.requests == []


class TestPositionsForAccountPortfolioEnvSupport:
    def test_env_supplies_portfolio_when_flag_absent(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = serve.on("GET", _ACCOUNT_POSITIONS, json=_positions_json())

        result = sbplus(
            "positions",
            "for-account",
            _ACCOUNT_NUMBER,
            env={"SMARTBROKER_PORTFOLIO": _PORTFOLIO_ID},
        )

        assert result.exit_code == 0, result.output
        assert _paths(route) == [
            f"{B2B}/portfolios/{_PORTFOLIO_ID}/account/{_ACCOUNT_NUMBER}/positions"
        ]

    def test_explicit_flag_overrides_env(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = serve.on("GET", _ACCOUNT_POSITIONS, json=_positions_json())

        result = sbplus(
            "positions",
            "for-account",
            _ACCOUNT_NUMBER,
            "--portfolio",
            _PORTFOLIO_ID,
            env={"SMARTBROKER_PORTFOLIO": "P-ENV"},
        )

        assert result.exit_code == 0, result.output
        assert _paths(route) == [
            f"{B2B}/portfolios/{_PORTFOLIO_ID}/account/{_ACCOUNT_NUMBER}/positions"
        ]


def test_positions_for_account_help_cites_model_fields(sbplus: Sbplus) -> None:
    result = sbplus("positions", "for-account", "--help")
    assert result.exit_code == 0
    helptext = unwrapped(result.output)
    assert "Portfolio.security_accounts[].accountNumber" in helptext
    assert "Portfolio.crypto_accounts[].accountNumber" in helptext


def test_positions_for_account_renders_isin(sbplus: Sbplus, serve: FakeBroker) -> None:
    serve.on("GET", _ACCOUNT_POSITIONS, json=_positions_json(isin="DE0007100000"))

    result = sbplus(
        "-o",
        "table",
        "positions",
        "for-account",
        _ACCOUNT_NUMBER,
        "--portfolio",
        _PORTFOLIO_ID,
    )

    assert result.exit_code == 0, result.output
    assert "DE0007100000" in result.stdout


def test_positions_for_account_missing_portfolio_id_non_tty_exits_nonzero(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    result = sbplus("positions", "for-account", _ACCOUNT_NUMBER)

    assert result.exit_code == _USAGE_EXIT
    assert "--portfolio" in result.output
    assert serve.requests == []


def test_positions_for_account_sdk_error_propagates_via_error_handler(
    sbplus: Sbplus, serve: FakeBroker, caplog: pytest.LogCaptureFixture
) -> None:
    serve.on("GET", _ACCOUNT_POSITIONS, status=500, json={"title": "server error"})

    with caplog.at_level(logging.WARNING, logger=_RETRY_LOGGER):
        result = sbplus(
            "positions",
            "for-account",
            _ACCOUNT_NUMBER,
            "--portfolio",
            _PORTFOLIO_ID,
        )

    assert result.exit_code == _RETRY_EXHAUSTED_EXIT
    assert "Retry Exhausted" in result.stderr


def test_positions_get_renders_matching_isin(sbplus: Sbplus, serve: FakeBroker) -> None:
    serve.paged("GET", _POSITIONS, [_position_json(isin=_POSITION_ISIN)])

    result = sbplus(
        "-o", "table", "positions", "get", _POSITION_ISIN, "--portfolio", _PORTFOLIO_ID
    )

    assert result.exit_code == 0, result.output
    assert _POSITION_ISIN in result.stdout


def test_positions_get_missing_isin_reports_identifier(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    serve.paged("GET", _POSITIONS, [_position_json(isin="DE0007100000")])

    result = sbplus("positions", "get", "US67066G1040", "--portfolio", _PORTFOLIO_ID)

    assert result.exit_code == _NOT_FOUND_EXIT
    assert "No position with ISIN US67066G1040 found." in result.output


def _wide_positions_output(sbplus: Sbplus, serve: FakeBroker) -> str:
    serve.on(
        "GET",
        _POSITIONS,
        json={"items": [_position_wide_json()], "size": 1, "total": 1},
    )
    result = sbplus("-o", "wide", "positions", "list", "--portfolio", _PORTFOLIO_ID)
    assert result.exit_code == 0, result.output
    return result.stdout


def test_positions_list_wide_columns(sbplus: Sbplus, serve: FakeBroker) -> None:
    output = _wide_positions_output(sbplus, serve)
    for header in (
        "Asset Short Code",
        "Market Value",
        "Profit/Loss Abs",
        "Profit/Loss Rel",
    ):
        assert header in output, f"Missing wide column header: {header!r}"


def test_positions_renamed_standard_headers(sbplus: Sbplus, serve: FakeBroker) -> None:
    output = _wide_positions_output(sbplus, serve)
    for header in ("Purchase Price", "Current Price", "Purchase Value"):
        assert header in output, f"Missing renamed header: {header!r}"
    for old_header in ("PurchasePrice", "CurrentPrice", "PurchaseValue"):
        assert old_header not in output, f"Old header still present: {old_header!r}"


class TestPositionsListAccountEnvSupport:

    def test_env_supplies_account_when_flag_absent(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = serve.on("GET", _ACCOUNT_POSITIONS, json=_positions_json())

        result = sbplus(
            "positions",
            "list",
            "--portfolio",
            _PORTFOLIO_ID,
            env={"SMARTBROKER_ACCOUNT": _ACCOUNT_NUMBER},
        )

        assert result.exit_code == 0, result.output
        assert _paths(route) == [
            f"{B2B}/portfolios/{_PORTFOLIO_ID}/account/{_ACCOUNT_NUMBER}/positions"
        ]

    def test_explicit_flag_overrides_env(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = serve.on("GET", _ACCOUNT_POSITIONS, json=_positions_json())

        result = sbplus(
            "positions",
            "list",
            "--portfolio",
            _PORTFOLIO_ID,
            "--account",
            _ACCOUNT_NUMBER,
            env={"SMARTBROKER_ACCOUNT": "DE0000000000"},
        )

        assert result.exit_code == 0, result.output
        assert _paths(route) == [
            f"{B2B}/portfolios/{_PORTFOLIO_ID}/account/{_ACCOUNT_NUMBER}/positions"
        ]


class TestPositionsListPortfolioEnvSupport:
    def test_env_supplies_portfolio_when_flag_absent(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = serve.on("GET", _POSITIONS, json=_positions_json())

        result = sbplus(
            "positions", "list", env={"SMARTBROKER_PORTFOLIO": _PORTFOLIO_ID}
        )

        assert result.exit_code == 0, result.output
        assert _paths(route) == [f"{B2B}/portfolios/{_PORTFOLIO_ID}/positions"]

    def test_explicit_flag_overrides_env(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = serve.on("GET", _POSITIONS, json=_positions_json())

        result = sbplus(
            "positions",
            "list",
            "--portfolio",
            _PORTFOLIO_ID,
            env={"SMARTBROKER_PORTFOLIO": "P-ENV"},
        )

        assert result.exit_code == 0, result.output
        assert _paths(route) == [f"{B2B}/portfolios/{_PORTFOLIO_ID}/positions"]

    def test_help_advertises_portfolio_env_var(self, sbplus: Sbplus) -> None:
        result = sbplus("positions", "list", "--help")

        assert result.exit_code == 0
        assert "SMARTBROKER_PORTFOLIO" in result.output


class TestPositionsListPageSizeEnvSupport:

    def test_env_supplies_page_size_when_flag_absent(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = serve.on("GET", _POSITIONS, json=_positions_json())

        result = sbplus(
            "positions",
            "list",
            "--portfolio",
            _PORTFOLIO_ID,
            env={"SMARTBROKER_PAGE_SIZE": "6"},
        )

        assert result.exit_code == 0, result.output
        assert _page_sizes(route) == ["6"]

    def test_explicit_flag_overrides_env(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = serve.on("GET", _POSITIONS, json=_positions_json())

        result = sbplus(
            "positions",
            "list",
            "--portfolio",
            _PORTFOLIO_ID,
            "--page-size",
            "15",
            env={"SMARTBROKER_PAGE_SIZE": "6"},
        )

        assert result.exit_code == 0, result.output
        assert _page_sizes(route) == ["15"]


def test_positions_get_detail_renders_labelled_fields(
    sbplus: Sbplus, serve: FakeBroker
) -> None:
    serve.paged("GET", _POSITIONS, [_position_wide_json()])

    result = sbplus(
        "-o", "detail", "positions", "get", "US0231351067", "--portfolio", _PORTFOLIO_ID
    )

    assert result.exit_code == 0, result.output
    for label in ("ISIN:", "Name:", "Units:", "Currency:", "MarketValue:"):
        assert label in result.stdout, f"Missing label: {label!r}"
    assert "Amazon.com Inc." in result.stdout
    assert "550.25" in result.stdout
