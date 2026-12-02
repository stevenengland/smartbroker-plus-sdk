"""Tests for how the orders CLI commands resolve options from the environment.

Every test drives ``sbplus`` through its public entry point against the fake
broker, and asserts what an operator observes: the output, the exit code and
the requests that reached the vendor.
"""

from tests._fake_broker import (
    B2B,
    FakeBroker,
)
from tests._recorded_requests import (
    json_of,
)
from tests.cli._harness import (
    Sbplus,
)
from tests.cli._orders_cmd_support import (
    CALCULATE,
    ORDERS,
    calc_response_json,
    numbered_order_json,
    orders_page,
    sent_params,
)


class TestExchangeEnvSupport:
    def _calc_args(self, *exchange: str) -> list[str]:
        return [
            "orders",
            "calculate",
            "--portfolio",
            "P1",
            "--isin",
            "US67066G1040",
            *exchange,
            "--direction",
            "buy",
            "--units",
            "1",
        ]

    def test_env_supplies_exchange_when_flag_absent(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = serve.on("POST", CALCULATE, json=calc_response_json())

        result = sbplus(*self._calc_args(), env={"SMARTBROKER_EXCHANGE": "NAD"})

        assert result.exit_code == 0, result.output
        assert json_of(route.requests[0])["exchange"] == "NAD"

    def test_explicit_flag_overrides_env(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = serve.on("POST", CALCULATE, json=calc_response_json())

        result = sbplus(
            *self._calc_args("--exchange", "EDG"),
            env={"SMARTBROKER_EXCHANGE": "NAD"},
        )

        assert result.exit_code == 0, result.output
        assert json_of(route.requests[0])["exchange"] == "EDG"


class TestPageSizeEnvSupport:
    def _page_size(
        self, sbplus: Sbplus, serve: FakeBroker, *args: str, env: dict[str, str]
    ) -> str:
        route = serve.on(
            "GET", f"{ORDERS}/open", json=orders_page(numbered_order_json(1))
        )
        result = sbplus("orders", "list", "--portfolio", "P1", *args, env=env)
        assert result.exit_code == 0, result.output
        page_size: str = sent_params(route)["pageSize"]
        return page_size

    def test_env_supplies_page_size_when_flag_absent(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        env = {"SMARTBROKER_PAGE_SIZE": "7"}
        assert self._page_size(sbplus, serve, env=env) == "7"

    def test_explicit_flag_overrides_env(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        env = {"SMARTBROKER_PAGE_SIZE": "7"}
        assert self._page_size(sbplus, serve, "--page-size", "13", env=env) == "13"

    def test_invalid_env_page_size_surfaces_bad_parameter_error(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        result = sbplus(
            "orders",
            "list",
            "--portfolio",
            "P1",
            env={"SMARTBROKER_PAGE_SIZE": "not-an-int"},
        )

        assert result.exit_code == 2
        assert "not-an-int" in result.output
        assert serve.requests == []


class TestRequiredOptionResolution:
    def test_missing_exchange_with_no_env_is_a_usage_error(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        result = sbplus(
            "orders",
            "calculate",
            "--portfolio",
            "P1",
            "--isin",
            "US67066G1040",
            "--direction",
            "buy",
            "--units",
            "1",
        )

        assert result.exit_code == 2
        assert "--exchange" in result.output
        assert serve.requests == []

    def test_help_advertises_env_vars_for_affected_options(
        self, sbplus: Sbplus
    ) -> None:
        result = sbplus("orders", "list", "--help")

        assert result.exit_code == 0
        assert "SMARTBROKER_EXCHANGE" in result.output
        assert "SMARTBROKER_PAGE_SIZE" in result.output


class TestPortfolioEnvSupport:
    def test_env_supplies_portfolio_when_flag_absent(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = serve.on(
            "GET",
            f"{B2B}/portfolios/P-ENV/orders/ORD0007",
            json=orders_page(numbered_order_json(7)),
        )

        result = sbplus(
            "orders", "get", "ORD0007", env={"SMARTBROKER_PORTFOLIO": "P-ENV"}
        )

        assert result.exit_code == 0, result.output
        assert route.hits == 1

    def test_explicit_flag_overrides_env(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        route = serve.on(
            "GET",
            f"{B2B}/portfolios/P-FLAG/orders/ORD0007",
            json=orders_page(numbered_order_json(7)),
        )

        result = sbplus(
            "orders",
            "get",
            "ORD0007",
            "--portfolio",
            "P-FLAG",
            env={"SMARTBROKER_PORTFOLIO": "P-ENV"},
        )

        assert result.exit_code == 0, result.output
        assert route.hits == 1

    def test_help_advertises_portfolio_env_var(self, sbplus: Sbplus) -> None:
        result = sbplus("orders", "get", "--help")

        assert result.exit_code == 0
        assert "SMARTBROKER_PORTFOLIO" in result.output
