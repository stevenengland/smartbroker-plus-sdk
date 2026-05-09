"""Tests for the orders realtime CLI subcommand."""

from typing import Any

import smartbroker_plus_sdk._cli._orders_realtime_cmd as orders_realtime_cmd_mod
from mockito import when
from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk._models._common import OrderDirection, OrderModel
from smartbroker_plus_sdk._models._orders import (
    CalculationRealtimeResponse,
    RealtimeOrderRequest,
)


def _make_realtime_calc_response(
    direction: OrderDirection = OrderDirection.BUY,
) -> CalculationRealtimeResponse:
    return CalculationRealtimeResponse.model_validate(
        {
            "orderData": {
                "depotNumber": "12345",
                "accountNumberForPayment": "67890",
                "transactionDirection": direction.value,
                "isin": "US0378331005",
                "securityIdentifier": "US0378331005",
                "custodyCountry": "DE",
                "exchange": "EDG",
                "tradeCurrency": "EUR",
                "exanteRequestid": "req-001",
                "buyingPower": "10000.00",
                "transactionNumber": "TXN001",
                "numbers": 1.0,
                "realtimePrice": 150.0,
                "quotation": "UNIT",
            },
            "fees": [],
        }
    )


class _FakeOrdersRealtimeCalculate:
    def __init__(self, response: CalculationRealtimeResponse) -> None:
        self._response = response
        self.last_request: RealtimeOrderRequest | None = None

    def calculate_realtime(
        self, portfolio_id: str, request: RealtimeOrderRequest
    ) -> CalculationRealtimeResponse:
        self.last_request = request
        return self._response


class _FakeClient:
    def __init__(self, orders: _FakeOrdersRealtimeCalculate) -> None:
        self.orders = orders


class TestCalculateRealtimeOrder:

    def test_sell_with_model_quote_wires_all_fields(self, runner: Any) -> None:
        calc_response = _make_realtime_calc_response(OrderDirection.SELL)
        fake_orders = _FakeOrdersRealtimeCalculate(calc_response)
        fake_client = _FakeClient(fake_orders)
        when(orders_realtime_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "realtime",
                "calculate",
                "--portfolio",
                "P",
                "--isin",
                "US0378331005",
                "--exchange",
                "EDG",
                "--direction",
                "sell",
                "--units",
                "1",
                "--custody-country",
                "DE",
                "--model",
                "quote",
            ],
        )

        assert result.exit_code == 0
        assert fake_orders.last_request is not None
        assert fake_orders.last_request.direction == OrderDirection.SELL
        assert fake_orders.last_request.isin == "US0378331005"
        assert fake_orders.last_request.exchange == "EDG"
        assert fake_orders.last_request.units == 1
        assert fake_orders.last_request.custody_country == "DE"
        assert fake_orders.last_request.model == OrderModel.QUOTE

    def test_buy_omits_optional_fields(self, runner: Any) -> None:
        calc_response = _make_realtime_calc_response(OrderDirection.BUY)
        fake_orders = _FakeOrdersRealtimeCalculate(calc_response)
        fake_client = _FakeClient(fake_orders)
        when(orders_realtime_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "realtime",
                "calculate",
                "--portfolio",
                "P",
                "--isin",
                "DE0007100000",
                "--exchange",
                "EDG",
                "--direction",
                "buy",
                "--units",
                "1",
            ],
        )

        assert result.exit_code == 0
        assert fake_orders.last_request is not None
        assert fake_orders.last_request.direction == OrderDirection.BUY
        assert fake_orders.last_request.custody_country is None
        assert fake_orders.last_request.model is None

    def test_invalid_direction_rejected(self, runner: Any) -> None:
        result = runner.invoke(
            app,
            [
                "orders",
                "realtime",
                "calculate",
                "--portfolio",
                "P",
                "--isin",
                "US0378331005",
                "--exchange",
                "EDG",
                "--direction",
                "xyz",
                "--units",
                "1",
            ],
        )

        assert result.exit_code == 2

    def test_missing_units_rejected(self, runner: Any) -> None:
        result = runner.invoke(
            app,
            [
                "orders",
                "realtime",
                "calculate",
                "--portfolio",
                "P",
                "--isin",
                "US0378331005",
                "--exchange",
                "EDG",
                "--direction",
                "buy",
            ],
        )

        assert result.exit_code == 2

    def test_vendor_4xx_surfaces_through_cli(self, runner: Any) -> None:
        from smartbroker_plus_sdk._exceptions import ValidationError

        calc_response = _make_realtime_calc_response(OrderDirection.BUY)
        fake_orders = _FakeOrdersRealtimeCalculate(calc_response)
        when(fake_orders).calculate_realtime(...).thenRaise(
            ValidationError("Invalid custody country")
        )
        fake_client = _FakeClient(fake_orders)
        when(orders_realtime_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "realtime",
                "calculate",
                "--portfolio",
                "P",
                "--isin",
                "US0378331005",
                "--exchange",
                "EDG",
                "--direction",
                "buy",
                "--custody-country",
                "INVALID",
                "--units",
                "1",
            ],
        )

        assert result.exit_code != 0
