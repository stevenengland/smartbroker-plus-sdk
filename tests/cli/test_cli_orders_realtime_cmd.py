"""Tests for the orders realtime CLI subcommand."""

import json
from typing import Any

import smartbroker_plus_sdk._cli._orders_realtime_cmd as orders_realtime_cmd_mod

from mockito import when
from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk._cli._two_factor_resolver import TWO_FACTOR_MISSING_POINTER
from smartbroker_plus_sdk import (
    AssetQuotation,
    InstrumentType,
    OrderDirection,
    OrderModel,
    OrderState,
    ValidityType,
)
from smartbroker_plus_sdk import (
    CalculatedOrder,
    CalculationResponse,
    CalculationRealtimeResponse,
    Order,
    RealtimeOrderRequest,
)
from tests.cli._two_factor_stubs import (  # private-import-allow: test-suite-internal helper
    stub_order_authorisation,
    stub_unavailable_order_authorisation,
    verify_order_authorisation_resolved,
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


def _make_order(order_id: int) -> Order:
    return Order.model_validate(
        {
            "id": order_id,
            "number": f"ORD{order_id:04d}",
            "isin": "US0378331005",
            "assetName": "Test Asset",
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
            "creationDateTime": "2024-01-01T10:00:00Z",
            "tradeCurrency": "EUR",
        }
    )


def _make_raw_realtime_calc_response() -> dict[str, object]:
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
            "exanteRequestid": "req-rt-001",
            "buyingPower": "10000.00",
            "transactionNumber": "TXN001",
            "numbers": 1.0,
            "realtimePrice": 150.0,
            "quotation": "UNIT",
        },
        "fees": [],
    }


def _make_render_compatible_response() -> CalculatedOrder:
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
                "lastPrice": "150.00",
            },
            "fees": [],
        }
    ).order_data


class _FakeOrdersRealtimeCalculate:
    def __init__(self, response: Any) -> None:
        self._response = response
        self.last_request: RealtimeOrderRequest | None = None

    def calculate_realtime(
        self, _portfolio_id: str, request: RealtimeOrderRequest
    ) -> Any:
        self.last_request = request
        return self._response


class _FakeOrdersRealtimePlace:
    def __init__(self, result: Order) -> None:
        self._result = result
        self.last_portfolio_id: str | None = None
        self.last_order_data: object = None
        self.last_customer_id: str | None = None
        self.call_count = 0

    def place_realtime(
        self,
        portfolio_id: str,
        order_data: object,
        customer_id: str | None = None,
    ) -> Order:
        self.last_portfolio_id = portfolio_id
        self.last_order_data = order_data
        self.last_customer_id = customer_id
        self.call_count += 1
        return self._result


class _FakeClient:
    def __init__(
        self,
        orders: _FakeOrdersRealtimeCalculate | _FakeOrdersRealtimePlace,
    ) -> None:
        self.orders = orders


class TestCalculateRealtimeOrder:

    def test_sell_with_model_quote_wires_all_fields(self, runner: Any) -> None:
        fake_orders = _FakeOrdersRealtimeCalculate(_make_render_compatible_response())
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
        fake_orders = _FakeOrdersRealtimeCalculate(_make_render_compatible_response())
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
        from smartbroker_plus_sdk import ValidationError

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


class TestOrdersRealtimePlace:

    def test_happy_path_places_order_and_renders(
        self, runner: Any, tmp_path: Any
    ) -> None:
        calc_file = tmp_path / "calc.json"
        calc_file.write_text(
            json.dumps(_make_raw_realtime_calc_response()), encoding="utf-8"
        )

        fake_orders = _FakeOrdersRealtimePlace(_make_order(42))
        fake_client = _FakeClient(fake_orders)

        stub_order_authorisation(orders_realtime_cmd_mod, "tok-123")
        when(orders_realtime_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "realtime",
                "place",
                "--portfolio",
                "P1",
                "--order-data-file",
                str(calc_file),
                "--yes",
            ],
        )

        assert result.exit_code == 0
        assert fake_orders.call_count == 1
        assert fake_orders.last_portfolio_id == "P1"

    def test_customer_id_passed_when_supplied(self, runner: Any, tmp_path: Any) -> None:
        calc_file = tmp_path / "calc.json"
        calc_file.write_text(
            json.dumps(_make_raw_realtime_calc_response()), encoding="utf-8"
        )

        fake_orders = _FakeOrdersRealtimePlace(_make_order(42))
        fake_client = _FakeClient(fake_orders)

        stub_order_authorisation(orders_realtime_cmd_mod, "tok-123")
        when(orders_realtime_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "realtime",
                "place",
                "--portfolio",
                "P1",
                "--order-data-file",
                str(calc_file),
                "--yes",
                "--customer-id",
                "CUST-42",
            ],
        )

        assert result.exit_code == 0
        assert fake_orders.last_customer_id == "CUST-42"

    def test_customer_id_none_when_omitted(self, runner: Any, tmp_path: Any) -> None:
        calc_file = tmp_path / "calc.json"
        calc_file.write_text(
            json.dumps(_make_raw_realtime_calc_response()), encoding="utf-8"
        )

        fake_orders = _FakeOrdersRealtimePlace(_make_order(42))
        fake_client = _FakeClient(fake_orders)

        stub_order_authorisation(orders_realtime_cmd_mod, "tok-123")
        when(orders_realtime_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "realtime",
                "place",
                "--portfolio",
                "P1",
                "--order-data-file",
                str(calc_file),
                "--yes",
            ],
        )

        assert result.exit_code == 0
        assert fake_orders.last_customer_id is None

    def test_stdin_input_behaves_like_file(self, runner: Any) -> None:
        raw = json.dumps(_make_raw_realtime_calc_response())

        fake_orders = _FakeOrdersRealtimePlace(_make_order(42))
        fake_client = _FakeClient(fake_orders)

        stub_order_authorisation(orders_realtime_cmd_mod, "tok-123")
        when(orders_realtime_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "realtime",
                "place",
                "--portfolio",
                "P1",
                "--order-data-file",
                "-",
                "--yes",
            ],
            input=raw,
        )

        assert result.exit_code == 0
        assert fake_orders.call_count == 1

    # Deliberate: these two name two-factor because the flag and its
    # missing-token message ARE the assertion. The rest of this module
    # takes its stub from tests.cli._two_factor_stubs and names nothing.
    def test_2fa_token_override_passed_to_resolver(
        self, runner: Any, tmp_path: Any
    ) -> None:
        calc_file = tmp_path / "calc.json"
        calc_file.write_text(
            json.dumps(_make_raw_realtime_calc_response()), encoding="utf-8"
        )

        fake_orders = _FakeOrdersRealtimePlace(_make_order(42))
        fake_client = _FakeClient(fake_orders)

        stub_order_authorisation(orders_realtime_cmd_mod, "explicit-id")
        when(orders_realtime_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "realtime",
                "place",
                "--portfolio",
                "P1",
                "--order-data-file",
                str(calc_file),
                "--yes",
                "--2fa-token",
                "explicit-id",
            ],
        )

        assert result.exit_code == 0
        verify_order_authorisation_resolved(orders_realtime_cmd_mod)

    def test_confirm_n_aborts_without_placing(self, runner: Any, tmp_path: Any) -> None:
        calc_file = tmp_path / "calc.json"
        calc_file.write_text(
            json.dumps(_make_raw_realtime_calc_response()), encoding="utf-8"
        )

        fake_orders = _FakeOrdersRealtimePlace(_make_order(42))
        fake_client = _FakeClient(fake_orders)

        stub_order_authorisation(orders_realtime_cmd_mod, "tok-123")
        when(orders_realtime_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "realtime",
                "place",
                "--portfolio",
                "P1",
                "--order-data-file",
                str(calc_file),
            ],
            input="n\n",
        )

        assert result.exit_code == 0
        assert "aborted by user" in result.output
        assert fake_orders.call_count == 0

    def test_missing_2fa_exits_with_pointer_message(
        self, runner: Any, tmp_path: Any
    ) -> None:
        calc_file = tmp_path / "calc.json"
        calc_file.write_text(
            json.dumps(_make_raw_realtime_calc_response()), encoding="utf-8"
        )

        stub_unavailable_order_authorisation(orders_realtime_cmd_mod)

        result = runner.invoke(
            app,
            [
                "orders",
                "realtime",
                "place",
                "--portfolio",
                "P1",
                "--order-data-file",
                str(calc_file),
            ],
        )

        assert result.exit_code != 0
        assert TWO_FACTOR_MISSING_POINTER in result.output

    def test_malformed_input_missing_order_data_key(
        self, runner: Any, tmp_path: Any
    ) -> None:
        bad_file = tmp_path / "bad.json"
        bad_file.write_text(json.dumps({"someOtherKey": "value"}), encoding="utf-8")

        stub_order_authorisation(orders_realtime_cmd_mod, "tok-123")

        result = runner.invoke(
            app,
            [
                "orders",
                "realtime",
                "place",
                "--portfolio",
                "P1",
                "--order-data-file",
                str(bad_file),
                "--yes",
            ],
        )

        assert result.exit_code != 0

    def test_vendor_4xx_surfaces_through_error_handler(
        self, runner: Any, tmp_path: Any
    ) -> None:
        from smartbroker_plus_sdk import ValidationError

        calc_file = tmp_path / "calc.json"
        calc_file.write_text(
            json.dumps(_make_raw_realtime_calc_response()), encoding="utf-8"
        )

        fake_orders = _FakeOrdersRealtimePlace(_make_order(42))
        when(fake_orders).place_realtime(...).thenRaise(
            ValidationError("ORDER_REJECTED: order rejected by vendor")
        )
        fake_client = _FakeClient(fake_orders)

        stub_order_authorisation(orders_realtime_cmd_mod, "tok-123")
        when(orders_realtime_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "realtime",
                "place",
                "--portfolio",
                "P1",
                "--order-data-file",
                str(calc_file),
                "--yes",
            ],
        )

        assert result.exit_code != 0


class TestRealtimeExchangeEnvSupport:

    def _calc_args(self, *, exchange: list[str]) -> list[str]:
        return [
            "orders",
            "realtime",
            "calculate",
            "--portfolio",
            "P",
            "--isin",
            "US0378331005",
            *exchange,
            "--direction",
            "buy",
            "--units",
            "1",
        ]

    def test_env_supplies_exchange_when_flag_absent(
        self, runner: Any, monkeypatch: Any
    ) -> None:
        monkeypatch.setenv("SMARTBROKER_EXCHANGE", "EDG")
        fake_orders = _FakeOrdersRealtimeCalculate(_make_render_compatible_response())
        when(orders_realtime_cmd_mod).make_client(...).thenReturn(
            _FakeClient(fake_orders)
        )

        result = runner.invoke(app, self._calc_args(exchange=[]))

        assert result.exit_code == 0, result.output + result.stderr
        assert fake_orders.last_request is not None
        assert fake_orders.last_request.exchange == "EDG"

    def test_explicit_flag_overrides_env(self, runner: Any, monkeypatch: Any) -> None:
        monkeypatch.setenv("SMARTBROKER_EXCHANGE", "EDG")
        fake_orders = _FakeOrdersRealtimeCalculate(_make_render_compatible_response())
        when(orders_realtime_cmd_mod).make_client(...).thenReturn(
            _FakeClient(fake_orders)
        )

        result = runner.invoke(app, self._calc_args(exchange=["--exchange", "NAD"]))

        assert result.exit_code == 0, result.output + result.stderr
        assert fake_orders.last_request is not None
        assert fake_orders.last_request.exchange == "NAD"


class _CapturingRealtimeCalculate(_FakeOrdersRealtimeCalculate):
    def __init__(self, response: Any) -> None:
        super().__init__(response)
        self.last_portfolio_id: str | None = None

    def calculate_realtime(
        self, _portfolio_id: str, request: RealtimeOrderRequest
    ) -> Any:
        self.last_portfolio_id = _portfolio_id
        return super().calculate_realtime(_portfolio_id, request)


class TestRealtimePortfolioEnvSupport:

    def _calc_args(self, *, portfolio: list[str]) -> list[str]:
        return [
            "orders",
            "realtime",
            "calculate",
            *portfolio,
            "--isin",
            "US0378331005",
            "--exchange",
            "EDG",
            "--direction",
            "buy",
            "--units",
            "1",
        ]

    def test_env_supplies_portfolio_when_flag_absent(
        self, runner: Any, monkeypatch: Any
    ) -> None:
        monkeypatch.setenv("SMARTBROKER_PORTFOLIO", "P-ENV")
        fake = _CapturingRealtimeCalculate(_make_render_compatible_response())
        when(orders_realtime_cmd_mod).make_client(...).thenReturn(_FakeClient(fake))

        result = runner.invoke(app, self._calc_args(portfolio=[]))

        assert result.exit_code == 0, result.output + result.stderr
        assert fake.last_portfolio_id == "P-ENV"

    def test_explicit_flag_overrides_env(self, runner: Any, monkeypatch: Any) -> None:
        monkeypatch.setenv("SMARTBROKER_PORTFOLIO", "P-ENV")
        fake = _CapturingRealtimeCalculate(_make_render_compatible_response())
        when(orders_realtime_cmd_mod).make_client(...).thenReturn(_FakeClient(fake))

        result = runner.invoke(
            app, self._calc_args(portfolio=["--portfolio", "P-FLAG"])
        )

        assert result.exit_code == 0, result.output + result.stderr
        assert fake.last_portfolio_id == "P-FLAG"

    def test_help_advertises_portfolio_env_var(self, runner: Any) -> None:
        result = runner.invoke(app, ["orders", "realtime", "calculate", "--help"])

        assert result.exit_code == 0
        assert "SMARTBROKER_PORTFOLIO" in result.output


class TestRealtimePlaceConfirmPromptPortfolioRendering:
    """Realtime place prompt surfaces the resolved portfolio (and env source)."""

    def test_env_sourced_portfolio_annotated_in_confirm_prompt(
        self, runner: Any, tmp_path: Any, monkeypatch: Any
    ) -> None:
        calc_file = tmp_path / "calc.json"
        calc_file.write_text(
            json.dumps(_make_raw_realtime_calc_response()), encoding="utf-8"
        )
        monkeypatch.setenv("SMARTBROKER_PORTFOLIO", "P-ENV")

        fake_orders = _FakeOrdersRealtimePlace(_make_order(42))
        fake_client = _FakeClient(fake_orders)

        stub_order_authorisation(orders_realtime_cmd_mod, "tok-123")
        when(orders_realtime_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            ["orders", "realtime", "place", "--order-data-file", str(calc_file)],
        )

        assert result.exit_code == 0, result.output + result.stderr
        assert "Portfolio: P-ENV  [env: SMARTBROKER_PORTFOLIO]" in result.output
        assert "aborted by user" in result.output
        assert fake_orders.call_count == 0

    def test_flag_sourced_portfolio_renders_without_annotation(
        self, runner: Any, tmp_path: Any
    ) -> None:
        calc_file = tmp_path / "calc.json"
        calc_file.write_text(
            json.dumps(_make_raw_realtime_calc_response()), encoding="utf-8"
        )

        fake_orders = _FakeOrdersRealtimePlace(_make_order(42))
        fake_client = _FakeClient(fake_orders)

        stub_order_authorisation(orders_realtime_cmd_mod, "tok-123")
        when(orders_realtime_cmd_mod).make_client(...).thenReturn(fake_client)

        result = runner.invoke(
            app,
            [
                "orders",
                "realtime",
                "place",
                "--portfolio",
                "P-FLAG",
                "--order-data-file",
                str(calc_file),
            ],
        )

        assert result.exit_code == 0, result.output + result.stderr
        assert "Portfolio: P-FLAG" in result.output
        assert "[env: SMARTBROKER_PORTFOLIO]" not in result.output
        assert "Account: 67890" in result.output
