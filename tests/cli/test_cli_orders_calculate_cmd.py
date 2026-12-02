"""Tests for the ``orders calculate`` CLI command.

Every test drives ``sbplus`` through its public entry point against the fake
broker, and asserts what an operator observes: the output, the exit code and
the requests that reached the vendor.
"""

import pytest

from tests._fake_broker import (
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
    calc_response_json,
    validation_problem,
)


class TestCalculateOrder:
    def _calculate(
        self, sbplus: Sbplus, serve: FakeBroker, *args: str, direction: str = "buy"
    ) -> dict[str, object]:
        route = serve.on("POST", CALCULATE, json=calc_response_json(direction.upper()))
        result = sbplus(
            "orders",
            "calculate",
            "--portfolio",
            "P1",
            "--isin",
            "US67066G1040",
            "--exchange",
            "NAD",
            "--direction",
            direction,
            "--units",
            "1",
            *args,
        )
        assert result.exit_code == 0, result.output
        assert route.hits == 1
        body: dict[str, object] = json_of(route.requests[0])
        return body

    def test_invalid_direction_rejected(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        result = sbplus(
            "orders",
            "calculate",
            "--portfolio",
            "P1",
            "--isin",
            "US67066G1040",
            "--exchange",
            "NAD",
            "--direction",
            "xyz",
            "--units",
            "1",
        )

        assert result.exit_code == 2
        assert serve.requests == []

    @pytest.mark.parametrize(("given", "wire"), [("buy", "BUY"), ("sell", "SELL")])
    def test_direction_input_round_trips_to_wire_direction(
        self, sbplus: Sbplus, serve: FakeBroker, given: str, wire: str
    ) -> None:
        body = self._calculate(
            sbplus, serve, "--custody-country", "DE", direction=given
        )

        assert body["direction"] == wire

    def test_sell_with_custody_country(self, sbplus: Sbplus, serve: FakeBroker) -> None:
        body = self._calculate(
            sbplus, serve, "--custody-country", "DE", direction="sell"
        )

        assert body["custodyCountry"] == "DE"

    def test_crypto_buy_with_account_number(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        body = self._calculate(
            sbplus,
            serve,
            "--custody-country",
            "DE_CRYPTO",
            "--account-number",
            "CRYPTO-001",
        )

        assert body["custodyCountry"] == "DE_CRYPTO"
        assert body["accountNumber"] == "CRYPTO-001"

    def test_tsl_happy_path(self, sbplus: Sbplus, serve: FakeBroker) -> None:
        body = self._calculate(
            sbplus,
            serve,
            "--model",
            "trailing_stop_loss",
            "--trailing-stop",
            "10",
            "--trailing-stop-type",
            "absolute",
            "--stop-limit",
            "30",
        )

        assert body["model"] == "TRAILING_STOP_LOSS"
        assert body["trailingStop"] == 10
        assert body["trailingStopType"] == "ABSOLUTE"
        assert body["stopLimit"] == 30

    def test_good_for_date_with_validity_datetime(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        body = self._calculate(
            sbplus,
            serve,
            "--validity-type",
            "good_for_date",
            "--validity-date-time",
            "2026-12-31T17:00:00Z",
        )

        assert body["validityType"] == "GOOD_FOR_DATE"
        assert body["validityDateTime"] == "2026-12-31T17:00:00Z"

    def test_undefined_validity_type_is_accepted(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        body = self._calculate(sbplus, serve, "--validity-type", "undefined")

        assert body["validityType"] == "UNDEFINED"

    def test_flags_omitted_are_not_sent(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        body = self._calculate(sbplus, serve)

        assert body == {
            "direction": "BUY",
            "isin": "US67066G1040",
            "exchange": "NAD",
            "model": "MARKET",
            "units": 1.0,
            "validityType": "GOOD_FOR_THE_DAY",
        }

    def test_vendor_4xx_surfaces_through_cli(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        serve.on(
            "POST",
            CALCULATE,
            status=400,
            json=validation_problem("Invalid custody country"),
        )

        result = sbplus(
            "orders",
            "calculate",
            "--portfolio",
            "P1",
            "--isin",
            "US67066G1040",
            "--exchange",
            "NAD",
            "--direction",
            "buy",
            "--custody-country",
            "INVALID",
            "--units",
            "1",
        )

        assert result.exit_code == 4
        assert "Validation Error" in result.output

    def test_market_buy_with_explicit_model_flag(
        self, sbplus: Sbplus, serve: FakeBroker
    ) -> None:
        body = self._calculate(sbplus, serve, "--model", "MARKET")

        assert body["model"] == "MARKET"
        assert body["direction"] == "BUY"

    def test_limit_buy_dispatches(self, sbplus: Sbplus, serve: FakeBroker) -> None:
        body = self._calculate(sbplus, serve, "--model", "LIMIT", "--limit", "5.0")

        assert body["model"] == "LIMIT"
        assert body["limit"] == pytest.approx(5.0)
