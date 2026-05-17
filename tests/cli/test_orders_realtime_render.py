"""Render tests for orders realtime calculate + place dispatched through shared views."""

import json
from io import StringIO
from typing import Any

from mockito import unstub, when
from rich.console import Console

import smartbroker_plus_sdk._cli._orders_realtime_cmd as orders_realtime_cmd_mod
import smartbroker_plus_sdk._cli._output as output_mod
from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk._cli._orders_cmd import CALCULATED_ORDER_VIEW, ORDER_VIEW
from smartbroker_plus_sdk._cli._output import render_json
from smartbroker_plus_sdk._models._common import (
    AssetQuotation,
    InstrumentType,
    OrderDirection,
    OrderModel,
    OrderState,
    ValidityType,
)
from smartbroker_plus_sdk._models._orders import (
    CalculatedOrder,
    CalculationResponse,
    Order,
)


def _make_calculated_order() -> CalculatedOrder:
    return CalculationResponse.model_validate(
        {
            "orderData": {
                "orderType": "MARKET",
                "buyingPower": "10000.00",
                "isin": "US0378331005",
                "securityIdentifier": "US0378331005",
                "depotNumber": "12345",
                "accountNumberForPayment": "67890",
                "exchange": "EDG",
                "transactionDirection": "BUY",
                "exanteRequestid": "req-001",
                "validity": "GOOD_FOR_THE_DAY",
                "quotation": "UNIT",
                "custodyCountry": "DE",
                "tradeCurrency": "EUR",
                "numbers": 1.0,
                "totalFee": "0.99",
                "lastPrice": "151.33",
                "accountBalance": "5000.00",
            },
            "fees": [],
        }
    ).order_data


def _make_order() -> Order:
    return Order.model_validate(
        {
            "id": 42,
            "number": "ORD0042",
            "isin": "US0378331005",
            "assetName": "Apple Inc.",
            "assetQuotation": AssetQuotation.UNIT,
            "instrumentType": InstrumentType.SHARE,
            "direction": OrderDirection.BUY,
            "exchange": "EDG",
            "units": 1.0,
            "model": OrderModel.MARKET,
            "status": OrderState.OPEN,
            "validityType": ValidityType.GOOD_FOR_THE_DAY,
            "isCancellable": True,
            "isModifiable": True,
            "creationDateTime": "2026-05-17T10:00:00Z",
            "tradeCurrency": "EUR",
        }
    )


def _raw_realtime_calc_payload() -> dict[str, object]:
    return {
        "orderData": {
            "depotNumber": "12345",
            "accountNumberForPayment": "67890",
            "transactionDirection": "BUY",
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
        }
    }


class _FakeOrdersCalcRealtime:
    def __init__(self, result: Any) -> None:
        self._result = result

    def calculate_realtime(self, _portfolio_id: str, _request: Any) -> Any:
        return self._result


class _FakeOrdersPlaceRealtime:
    def __init__(self, result: Order) -> None:
        self._result = result
        self.call_count = 0

    def place_realtime(
        self, _portfolio_id: str, _order_data: Any, _customer_id: Any = None
    ) -> Order:
        self.call_count += 1
        return self._result


class _FakeClient:
    def __init__(self, orders: Any) -> None:
        self.orders = orders


def _capture(callable_fn: Any) -> str:
    buf = StringIO()
    orig = output_mod._console
    output_mod._console = Console(file=buf, width=300, no_color=True)
    try:
        callable_fn()
        return buf.getvalue()
    finally:
        output_mod._console = orig


def _calculate_realtime_argv() -> list[str]:
    return [
        "orders",
        "realtime",
        "calculate",
        "--portfolio",
        "P1",
        "--isin",
        "US0378331005",
        "--exchange",
        "EDG",
        "--direction",
        "buy",
        "--units",
        "1",
    ]


def _place_realtime_argv(calc_file: Any) -> list[str]:
    return [
        "orders",
        "realtime",
        "place",
        "--portfolio",
        "P1",
        "--order-data-file",
        str(calc_file),
        "--yes",
    ]


def _stub_two_factor() -> None:
    when(orders_realtime_cmd_mod).resolve_two_factor_source(...).thenReturn(
        lambda _: "tok"
    )


class TestRealtimeCalculateDefaultTable:
    def teardown_method(self) -> None:
        unstub()

    def test_default_output_emits_standard_headers(self, runner: Any) -> None:
        fake_orders = _FakeOrdersCalcRealtime(_make_calculated_order())
        when(orders_realtime_cmd_mod).make_client(...).thenReturn(
            _FakeClient(fake_orders)
        )

        output = _capture(
            lambda: runner.invoke(app, ["-o", "table", *_calculate_realtime_argv()])
        )

        for col in CALCULATED_ORDER_VIEW.standard:
            assert col.header in output, f"Missing standard header: {col.header!r}"


class TestRealtimeCalculateJsonByteIdentity:
    def teardown_method(self) -> None:
        unstub()

    def test_json_output_byte_identical_to_render_json(self, runner: Any) -> None:
        calculated_order = _make_calculated_order()
        fake_orders = _FakeOrdersCalcRealtime(calculated_order)
        when(orders_realtime_cmd_mod).make_client(...).thenReturn(
            _FakeClient(fake_orders)
        )

        post_change = _capture(
            lambda: runner.invoke(app, ["-o", "json", *_calculate_realtime_argv()])
        )
        pre_change = _capture(lambda: render_json(calculated_order))

        assert post_change == pre_change


class TestRealtimePlaceDefaultTable:
    def teardown_method(self) -> None:
        unstub()

    def test_default_output_emits_order_view_standard_headers(
        self, runner: Any, tmp_path: Any
    ) -> None:
        calc_file = tmp_path / "calc.json"
        calc_file.write_text(json.dumps(_raw_realtime_calc_payload()))
        _stub_two_factor()
        order = _make_order()
        fake_orders = _FakeOrdersPlaceRealtime(order)
        when(orders_realtime_cmd_mod).make_client(...).thenReturn(
            _FakeClient(fake_orders)
        )

        output = _capture(
            lambda: runner.invoke(
                app, ["-o", "table", *_place_realtime_argv(calc_file)]
            )
        )

        assert fake_orders.call_count == 1
        for col in ORDER_VIEW.standard:
            assert col.header in output, f"Missing ORDER_VIEW header: {col.header!r}"


class TestRealtimePlaceJsonByteIdentity:
    def teardown_method(self) -> None:
        unstub()

    def test_json_output_byte_identical_to_render_json(
        self, runner: Any, tmp_path: Any
    ) -> None:
        calc_file = tmp_path / "calc.json"
        calc_file.write_text(json.dumps(_raw_realtime_calc_payload()))
        _stub_two_factor()
        order = _make_order()
        fake_orders = _FakeOrdersPlaceRealtime(order)
        when(orders_realtime_cmd_mod).make_client(...).thenReturn(
            _FakeClient(fake_orders)
        )

        post_change = _capture(
            lambda: runner.invoke(app, ["-o", "json", *_place_realtime_argv(calc_file)])
        )
        pre_change = _capture(lambda: render_json(order))

        assert post_change == pre_change
