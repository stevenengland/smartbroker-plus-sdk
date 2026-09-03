"""Render tests for `orders modification calculate` and `orders modification modify`.

Verifies dispatch through CALCULATED_MODIFICATION_VIEW and ORDER_VIEW.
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
from smartbroker_plus_sdk._cli._order_views import ORDER_VIEW
from smartbroker_plus_sdk._cli._orders_modification_cmd import (
    CALCULATED_MODIFICATION_VIEW,
)
from smartbroker_plus_sdk._cli._output import render_json
from smartbroker_plus_sdk import (
    AssetQuotation,
    InstrumentType,
    OrderDirection,
    OrderModel,
    OrderState,
    ValidityType,
)
from smartbroker_plus_sdk import CalculatedModificationValuesResponse
from smartbroker_plus_sdk import Order
from smartbroker_plus_sdk.trading import (
    ModificationCalculationRequest,
    ModificationRequest,
)
from tests.cli._two_factor_stubs import (  # private-import-allow: test-suite-internal helper
    stub_order_authorisation,
)


def _make_modification_calc_response() -> CalculatedModificationValuesResponse:
    return CalculatedModificationValuesResponse.model_validate(
        {
            "modificationValues": {
                "model": "LIMIT",
                "limit": 105.0,
                "validityType": "GOOD_FOR_THE_DAY",
                "exanteRequestid": "req-001",
            }
        }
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
    def __init__(self, result: CalculatedModificationValuesResponse) -> None:
        self._result = result

    def calculate_modification(
        self,
        _portfolio_id: str,
        _order_id: str,
        _request: ModificationCalculationRequest,
    ) -> CalculatedModificationValuesResponse:
        return self._result


class _FakeOrderModificationsModify:
    def __init__(self, result: Order) -> None:
        self._result = result
        self.call_count = 0

    def modify_order(
        self, _portfolio_id: str, _order_id: str, _request: ModificationRequest
    ) -> Order:
        self.call_count += 1
        return self._result


class _FakeClient:
    def __init__(self, order_modifications: Any) -> None:
        self.order_modifications = order_modifications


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


class TestModificationCalculateDefaultTable:
    def teardown_method(self) -> None:
        unstub()

    def test_default_output_emits_standard_headers(
        self, runner: Any, tmp_path: Any
    ) -> None:
        calc_file = tmp_path / "calc.json"
        calc_file.write_text(json.dumps(_calc_request_payload()), encoding="utf-8")
        fake_orders = _FakeOrderModificationsCalc(_make_modification_calc_response())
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
                    "ORD001",
                    "--portfolio",
                    "P1",
                    "--order-data-file",
                    str(calc_file),
                ],
            )
        )

        for col in CALCULATED_MODIFICATION_VIEW.standard:
            assert col.header in output, f"Missing standard header: {col.header!r}"


class TestModificationCalculateJsonByteIdentity:
    def teardown_method(self) -> None:
        unstub()

    def test_json_output_byte_identical_to_render_json(
        self, runner: Any, tmp_path: Any
    ) -> None:
        calc_file = tmp_path / "calc.json"
        calc_file.write_text(json.dumps(_calc_request_payload()), encoding="utf-8")
        calc_response = _make_modification_calc_response()
        fake_orders = _FakeOrderModificationsCalc(calc_response)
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
                    "ORD001",
                    "--portfolio",
                    "P1",
                    "--order-data-file",
                    str(calc_file),
                ],
            )
        )
        pre_change = _capture(lambda: render_json(calc_response))

        assert post_change == pre_change


class TestModificationModifyDefaultTable:
    def teardown_method(self) -> None:
        unstub()

    def test_default_output_emits_order_view_standard_headers(
        self, runner: Any, tmp_path: Any
    ) -> None:
        modify_file = tmp_path / "modify.json"
        modify_file.write_text(json.dumps(_modify_request_payload()), encoding="utf-8")
        stub_order_authorisation(mod)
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
                    "ORD001",
                    "--portfolio",
                    "P1",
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
        modify_file.write_text(json.dumps(_modify_request_payload()), encoding="utf-8")
        stub_order_authorisation(mod)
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
                    "ORD001",
                    "--portfolio",
                    "P1",
                    "--order-data-file",
                    str(modify_file),
                    "--yes",
                ],
            )
        )
        pre_change = _capture(lambda: render_json(order))

        assert post_change == pre_change
