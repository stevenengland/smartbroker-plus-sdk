"""Render tests for `orders place` dispatched through ORDER_VIEW."""

import json
from io import StringIO
from typing import Any

from mockito import unstub, when
from rich.console import Console

import smartbroker_plus_sdk._cli._orders_cmd as orders_cmd_mod
import smartbroker_plus_sdk._cli._output as output_mod
from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk._cli._order_views import ORDER_VIEW
from smartbroker_plus_sdk._cli._output import render_json
from smartbroker_plus_sdk import (
    AssetQuotation,
    InstrumentType,
    OrderDirection,
    OrderModel,
    OrderState,
    ValidityType,
)
from smartbroker_plus_sdk import Order
from tests.cli._two_factor_stubs import (  # private-import-allow: test-suite-internal helper
    stub_order_authorisation,
)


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


def _raw_calc_payload() -> dict[str, object]:
    return {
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
            "settleAmount": "52.32",
        },
        "fees": [],
    }


class _FakeOrdersPlace:
    def __init__(self, result: Order) -> None:
        self._result = result
        self.call_count = 0

    def place(self, portfolio_id: str, order_data: object) -> Order:
        self.call_count += 1
        return self._result


class _FakeClient:
    def __init__(self, orders: _FakeOrdersPlace) -> None:
        self.orders = orders


def _capture(callable_fn: Any) -> str:
    buf = StringIO()
    orig = output_mod._console
    output_mod._console = Console(
        file=buf, width=300, no_color=True, force_terminal=False, legacy_windows=False
    )
    try:
        callable_fn()
        return buf.getvalue()
    finally:
        output_mod._console = orig


def _place_argv(calc_file: Any, *extra: str) -> list[str]:
    return [
        "orders",
        "place",
        "--portfolio",
        "P1",
        "--order-data-file",
        str(calc_file),
        "--yes",
        *extra,
    ]


class TestPlaceRendersDefaultTable:
    def teardown_method(self) -> None:
        unstub()

    def test_default_output_emits_order_view_standard_headers(
        self, runner: Any, tmp_path: Any
    ) -> None:
        calc_file = tmp_path / "calc.json"
        calc_file.write_text(json.dumps(_raw_calc_payload()), encoding="utf-8")
        stub_order_authorisation(orders_cmd_mod)
        fake_orders = _FakeOrdersPlace(_make_order())
        when(orders_cmd_mod).make_client(...).thenReturn(_FakeClient(fake_orders))

        output = _capture(
            lambda: runner.invoke(app, ["-o", "table", *_place_argv(calc_file)])
        )

        assert fake_orders.call_count == 1
        for col in ORDER_VIEW.standard:
            assert col.header in output, f"Missing ORDER_VIEW header: {col.header!r}"


class TestPlaceJsonByteIdentity:
    def teardown_method(self) -> None:
        unstub()

    def test_json_output_byte_identical_to_render_json(
        self, runner: Any, tmp_path: Any
    ) -> None:
        calc_file = tmp_path / "calc.json"
        calc_file.write_text(json.dumps(_raw_calc_payload()), encoding="utf-8")
        stub_order_authorisation(orders_cmd_mod)
        order = _make_order()
        fake_orders = _FakeOrdersPlace(order)
        when(orders_cmd_mod).make_client(...).thenReturn(_FakeClient(fake_orders))

        post_change = _capture(
            lambda: runner.invoke(app, ["-o", "json", *_place_argv(calc_file)])
        )
        pre_change = _capture(lambda: render_json(order))

        assert post_change == pre_change
