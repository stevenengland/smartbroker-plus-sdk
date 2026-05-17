"""Render tests for `orders calculate` dispatched through CALCULATED_ORDER_VIEW."""

from io import StringIO
from typing import Any, Optional

from mockito import unstub, when
from rich.console import Console

import smartbroker_plus_sdk._cli._orders_cmd as orders_cmd_mod
import smartbroker_plus_sdk._cli._output as output_mod
from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk._cli._orders_cmd import CALCULATED_ORDER_VIEW
from smartbroker_plus_sdk._cli._output import render_json
from smartbroker_plus_sdk._models._orders import (
    CalculatedOrder,
    CalculationResponse,
    OrderRequest,
)


def _make_calc_response() -> CalculationResponse:
    return CalculationResponse.model_validate(
        {
            "orderData": {
                "orderType": "MARKET",
                "buyingPower": "10000.00",
                "isin": "US67066G1040",
                "securityIdentifier": "US67066G1040",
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
                "lastPrice": "51.33",
            },
            "fees": [],
        }
    )


class _FakeOrdersCalculate:
    def __init__(self, response: CalculationResponse) -> None:
        self._response = response
        self.last_request: Optional[OrderRequest] = None

    def calculate(
        self, portfolio_id: str, request: OrderRequest
    ) -> CalculationResponse:
        self.last_request = request
        return self._response


class _FakeClient:
    def __init__(self, orders: _FakeOrdersCalculate) -> None:
        self.orders = orders


def _calculate_argv() -> list[str]:
    return [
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
        "--units",
        "1",
    ]


def _capture(callable_fn: Any) -> str:
    buf = StringIO()
    orig = output_mod._console
    output_mod._console = Console(file=buf, width=300, no_color=True)
    try:
        callable_fn()
        return buf.getvalue()
    finally:
        output_mod._console = orig


class TestCalculateRendersDefaultTable:
    def teardown_method(self) -> None:
        unstub()

    def test_default_output_emits_standard_headers(self, runner: Any) -> None:
        fake_orders = _FakeOrdersCalculate(_make_calc_response())
        when(orders_cmd_mod).make_client(...).thenReturn(_FakeClient(fake_orders))

        output = _capture(
            lambda: runner.invoke(app, ["-o", "table", *_calculate_argv()])
        )

        for col in CALCULATED_ORDER_VIEW.standard:
            assert col.header in output, f"Missing standard header: {col.header!r}"


class TestCalculateJsonByteIdentity:
    def teardown_method(self) -> None:
        unstub()

    def test_json_output_byte_identical_to_render_json(self, runner: Any) -> None:
        calc_response = _make_calc_response()
        fake_orders = _FakeOrdersCalculate(calc_response)
        when(orders_cmd_mod).make_client(...).thenReturn(_FakeClient(fake_orders))

        post_change = _capture(
            lambda: runner.invoke(app, ["-o", "json", *_calculate_argv()])
        )
        pre_change = _capture(lambda: render_json(calc_response.order_data))

        assert post_change == pre_change


class TestCalculateDetailSections:
    def teardown_method(self) -> None:
        unstub()

    def test_detail_emits_three_section_headers_in_order(self, runner: Any) -> None:
        fake_orders = _FakeOrdersCalculate(_make_calc_response())
        when(orders_cmd_mod).make_client(...).thenReturn(_FakeClient(fake_orders))

        result = runner.invoke(app, ["-o", "detail", *_calculate_argv()])

        assert result.exit_code == 0
        identity_idx = result.output.find("─── Identity ───")
        params_idx = result.output.find("─── Order params ───")
        fees_idx = result.output.find("─── Fees & costs ───")
        assert identity_idx != -1, "Identity section missing"
        assert params_idx != -1, "Order params section missing"
        assert fees_idx != -1, "Fees & costs section missing"
        assert identity_idx < params_idx < fees_idx, "sections out of order"

    def test_detail_emits_indented_field_lines(self, runner: Any) -> None:
        fake_orders = _FakeOrdersCalculate(_make_calc_response())
        when(orders_cmd_mod).make_client(...).thenReturn(_FakeClient(fake_orders))

        result = runner.invoke(app, ["-o", "detail", *_calculate_argv()])

        assert result.exit_code == 0
        assert "  ISIN: US67066G1040" in result.output


class TestCalculateWideHeaders:
    def teardown_method(self) -> None:
        unstub()

    def test_wide_emits_standard_then_wide_no_dup(self, runner: Any) -> None:
        fake_orders = _FakeOrdersCalculate(_make_calc_response())
        when(orders_cmd_mod).make_client(...).thenReturn(_FakeClient(fake_orders))

        output = _capture(
            lambda: runner.invoke(app, ["-o", "wide", *_calculate_argv()])
        )

        for col in CALCULATED_ORDER_VIEW.standard:
            assert col.header in output, f"Missing std header: {col.header!r}"
        for col in CALCULATED_ORDER_VIEW.wide:
            assert col.header in output, f"Missing wide header: {col.header!r}"

        std_headers = [c.header for c in CALCULATED_ORDER_VIEW.standard]
        wide_headers = [c.header for c in CALCULATED_ORDER_VIEW.wide]
        assert not (
            set(std_headers) & set(wide_headers)
        ), "wide must not duplicate any standard header"


def test_calculated_order_view_is_for_calculated_order() -> None:
    sample = _make_calc_response().order_data
    assert isinstance(sample, CalculatedOrder)
    for col in CALCULATED_ORDER_VIEW.standard:
        col.accessor(sample)
    for col in CALCULATED_ORDER_VIEW.wide:
        col.accessor(sample)
