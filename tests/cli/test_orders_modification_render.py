"""Render tests for `orders modification calculate` and `orders modification modify`.

Verifies dispatch through CALCULATED_ORDER_VIEW and ORDER_VIEW.
"""

from __future__ import annotations

import json
from io import StringIO
from typing import Any

from mockito import unstub, when
from rich.console import Console

import smartbroker_plus_sdk._cli._orders_modification_cmd as mod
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
                "exchange": "NAD",
                "transactionDirection": "BUY",
                "exanteRequestid": "req-001",
                "validity": "GOOD_FOR_THE_DAY",
                "quotation": "UNIT",
                "custodyCountry": "DE",
                "tradeCurrency": "EUR",
                "numbers": 1.0,
                "totalFee": "0.99",
                "totalTax": "0.00",
                "settleAmount": "52.32",
                "accountBalance": "5000.00",
                "lastPrice": "151.33",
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


def _calc_request_payload() -> dict[str, object]:
    return {
        "order_data": {
            "id": 42,
            "number": "ORD0042",
            "isin": "US0378331005",
            "assetName": "Apple Inc.",
            "assetQuotation": "UNIT",
            "instrumentType": "SHARE",
            "direction": "BUY",
            "exchange": "EDG",
            "units": 1.0,
            "model": "MARKET",
            "status": "OPEN",
            "validityType": "GOOD_FOR_THE_DAY",
            "isCancellable": True,
            "isModifiable": True,
            "creationDateTime": "2026-05-17T10:00:00Z",
            "tradeCurrency": "EUR",
        },
        "limit": 105.0,
    }


def _modify_request_payload() -> dict[str, object]:
    return {
        "order_data": {
            "id": 42,
            "number": "ORD0042",
            "isin": "US0378331005",
            "assetName": "Apple Inc.",
            "assetQuotation": "UNIT",
            "instrumentType": "SHARE",
            "direction": "BUY",
            "exchange": "EDG",
            "units": 1.0,
            "model": "MARKET",
            "status": "OPEN",
            "validityType": "GOOD_FOR_THE_DAY",
            "isCancellable": True,
            "isModifiable": True,
            "creationDateTime": "2026-05-17T10:00:00Z",
            "tradeCurrency": "EUR",
        },
        "calculated": {"limit": 105.0, "exanteRequestid": "x"},
        "modification_values": {"limit": 105.0},
    }


class _FakeOrderModificationsCalc:
    def __init__(self, result: Any) -> None:
        self._result = result

    def calculate_modification(self, *_: Any) -> Any:
        return self._result


class _FakeOrderModificationsModify:
    def __init__(self, result: Order) -> None:
        self._result = result
        self.call_count = 0

    def modify_order(self, *_: Any) -> Order:
        self.call_count += 1
        return self._result


class _FakeClient:
    def __init__(self, order_modifications: Any) -> None:
        self.order_modifications = order_modifications


def _capture(callable_fn: Any) -> str:
    buf = StringIO()
    orig = output_mod._console
    output_mod._console = Console(file=buf, width=300, no_color=True)
    try:
        callable_fn()
        return buf.getvalue()
    finally:
        output_mod._console = orig


def _stub_two_factor() -> None:
    when(mod).resolve_two_factor_source(...).thenReturn(lambda _: "tok")


class TestModificationCalculateDefaultTable:
    def teardown_method(self) -> None:
        unstub()

    def test_default_output_emits_standard_headers(
        self, runner: Any, tmp_path: Any
    ) -> None:
        calc_file = tmp_path / "calc.json"
        calc_file.write_text(json.dumps(_calc_request_payload()))
        fake_orders = _FakeOrderModificationsCalc(_make_calculated_order())
        when(mod).make_client(...).thenReturn(_FakeClient(fake_orders))

        output = _capture(
            lambda: runner.invoke(
                app,
                [
                    "-o",
                    "table",
                    "orders",
                    "modification",
                    "calculate",
                    "P1",
                    "ORD001",
                    "--order-data-file",
                    str(calc_file),
                ],
            )
        )

        for col in CALCULATED_ORDER_VIEW.standard:
            assert col.header in output, f"Missing standard header: {col.header!r}"


class TestModificationCalculateJsonByteIdentity:
    def teardown_method(self) -> None:
        unstub()

    def test_json_output_byte_identical_to_render_json(
        self, runner: Any, tmp_path: Any
    ) -> None:
        calc_file = tmp_path / "calc.json"
        calc_file.write_text(json.dumps(_calc_request_payload()))
        calculated_order = _make_calculated_order()
        fake_orders = _FakeOrderModificationsCalc(calculated_order)
        when(mod).make_client(...).thenReturn(_FakeClient(fake_orders))

        post_change = _capture(
            lambda: runner.invoke(
                app,
                [
                    "-o",
                    "json",
                    "orders",
                    "modification",
                    "calculate",
                    "P1",
                    "ORD001",
                    "--order-data-file",
                    str(calc_file),
                ],
            )
        )
        pre_change = _capture(lambda: render_json(calculated_order))

        assert post_change == pre_change


class TestModificationModifyDefaultTable:
    def teardown_method(self) -> None:
        unstub()

    def test_default_output_emits_order_view_standard_headers(
        self, runner: Any, tmp_path: Any
    ) -> None:
        modify_file = tmp_path / "modify.json"
        modify_file.write_text(json.dumps(_modify_request_payload()))
        _stub_two_factor()
        order = _make_order()
        fake_orders = _FakeOrderModificationsModify(order)
        when(mod).make_client(...).thenReturn(_FakeClient(fake_orders))

        output = _capture(
            lambda: runner.invoke(
                app,
                [
                    "-o",
                    "table",
                    "orders",
                    "modification",
                    "modify",
                    "P1",
                    "ORD001",
                    "--order-data-file",
                    str(modify_file),
                    "--yes",
                ],
            )
        )

        assert fake_orders.call_count == 1
        for col in ORDER_VIEW.standard:
            assert col.header in output, f"Missing ORDER_VIEW header: {col.header!r}"


class TestModificationModifyJsonByteIdentity:
    def teardown_method(self) -> None:
        unstub()

    def test_json_output_byte_identical_to_render_json(
        self, runner: Any, tmp_path: Any
    ) -> None:
        modify_file = tmp_path / "modify.json"
        modify_file.write_text(json.dumps(_modify_request_payload()))
        _stub_two_factor()
        order = _make_order()
        fake_orders = _FakeOrderModificationsModify(order)
        when(mod).make_client(...).thenReturn(_FakeClient(fake_orders))

        post_change = _capture(
            lambda: runner.invoke(
                app,
                [
                    "-o",
                    "json",
                    "orders",
                    "modification",
                    "modify",
                    "P1",
                    "ORD001",
                    "--order-data-file",
                    str(modify_file),
                    "--yes",
                ],
            )
        )
        pre_change = _capture(lambda: render_json(order))

        assert post_change == pre_change
