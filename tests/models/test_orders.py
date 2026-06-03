"""Tests for order model serialization and deserialization."""

import json
from pathlib import Path
from typing import TypedDict

import pytest
from pydantic import ValidationError

from smartbroker_plus_sdk import (
    AssetQuotation,
    CalculatedOrder,
    CalculatedOrderRequest,
    CalculatedRealtimeOrder,
    CalculatedRealtimeOrderRequest,
    CalculationRealtimeResponse,
    CalculationResponse,
)
from smartbroker_plus_sdk import (
    Fee,
    InstrumentType,
    Order,
    OrderDirection,
    OrderModel,
    OrderRequest,
    OrderState,
    Orders,
)
from smartbroker_plus_sdk import RealtimeOrderRequest, TrailingStopType, ValidityType

# StatusDetail has no public counterpart; retained as internal import per public-surface exception rule (see issue #45).
from smartbroker_plus_sdk._models._common import StatusDetail

# ---------------------------------------------------------------------------
# JSON builders — shared by multiple test classes
# ---------------------------------------------------------------------------


class _MarketOrderKwargs(TypedDict):
    direction: OrderDirection
    isin: str
    exchange: str
    model: OrderModel
    units: float


def _market_order_kwargs() -> _MarketOrderKwargs:
    return {
        "direction": OrderDirection.BUY,
        "isin": "US67066G1040",
        "exchange": "NAD",
        "model": OrderModel.MARKET,
        "units": 10.0,
    }


def _fee_json() -> dict[str, object]:
    return {
        "includedInAmount": True,
        "manuallyCalculated": False,
        "calculatedBeforehand": False,
        "transactionFeeShortcode": "TXN",
        "feeTypeId": "FT-1",
        "feeTypeLabel": "Transaction Fee",
        "percentageValue": "0.25",
        "feeInPaymentCurrency": "1.50",
        "feeInTradeCurrency": "1.50",
        "relevantForGrossTrades": True,
        "relevantForNetTrades": False,
        "exportType": "EX_ANTE",
    }


def _calculated_order_json() -> dict[str, object]:
    return {
        "orderType": "MARKET",
        "buyingPower": "10000.00",
        "isin": "US67066G1040",
        "securityIdentifier": "SEC-1",
        "depotNumber": "D-1",
        "accountNumberForPayment": "ACC-1",
        "exchange": "NAD",
        "transactionDirection": "BUY",
        "exanteRequestid": "req-abc",
        "validity": "GOOD_FOR_THE_DAY",
        "quotation": "UNIT",
        "custodyCountry": "DE",
        "tradeCurrency": "EUR",
        "numbers": 10.0,
        "instrumentType": "SHARE",
        "totalFee": "1.50",
        "tradeAmount": "1350.00",
        "settleAmount": "1351.50",
        "accountBalance": "12000.00",
        "lastPrice": "135.00",
    }


def _calculated_realtime_order_json() -> dict[str, object]:
    return {
        "depotNumber": "D-1",
        "accountNumberForPayment": "ACC-1",
        "transactionDirection": "BUY",
        "isin": "US67066G1040",
        "securityIdentifier": "SEC-1",
        "custodyCountry": "DE",
        "exchange": "NAD",
        "tradeCurrency": "EUR",
        "exanteRequestid": "req-rt",
        "buyingPower": "10000.00",
        "transactionNumber": "TXN-1",
        "numbers": 5.0,
        "realtimePrice": 135.5,
        "quotation": "UNIT",
        "totalFee": "1.00",
    }


def _order_json() -> dict[str, object]:
    return {
        "id": 12345,
        "number": "ORD-001",
        "isin": "US67066G1040",
        "assetName": "Nvidia Corp.",
        "assetQuotation": "UNIT",
        "instrumentType": "SHARE",
        "direction": "BUY",
        "exchange": "NAD",
        "units": 10.0,
        "model": "MARKET",
        "status": "OPEN",
        "validityType": "GOOD_FOR_THE_DAY",
        "isCancellable": True,
        "isModifiable": False,
        "creationDateTime": "2026-04-01T10:00:00Z",
        "tradeCurrency": "EUR",
    }


# ---------------------------------------------------------------------------
# OrderRequest
# ---------------------------------------------------------------------------


class TestOrderRequest:
    """OrderRequest serializes SDK-side snake_case to API camelCase."""

    def test_market_order_serializes_required_fields(self) -> None:
        req = OrderRequest(**_market_order_kwargs())
        payload = req.model_dump(by_alias=True, exclude_none=True)
        assert payload == {
            "direction": "BUY",
            "isin": "US67066G1040",
            "exchange": "NAD",
            "model": "MARKET",
            "units": 10.0,
        }

    def test_limit_order_includes_limit(self) -> None:
        req = OrderRequest(
            **_market_order_kwargs(),
            limit=135.5,
        )
        payload = req.model_dump(by_alias=True, exclude_none=True)
        assert "limit" in payload

    def test_trailing_stop_loss_includes_tsl_fields(self) -> None:
        req = OrderRequest(
            direction=OrderDirection.SELL,
            isin="US67066G1040",
            exchange="NAD",
            model=OrderModel.TRAILING_STOP_LOSS,
            units=1.0,
            trailing_stop=10.0,
            trailing_stop_type=TrailingStopType.ABSOLUTE,
            stop_limit=30.0,
        )
        payload = req.model_dump(by_alias=True, exclude_none=True)
        assert "trailingStop" in payload
        assert payload["trailingStopType"] == "ABSOLUTE"
        assert "stopLimit" in payload

    def test_oco_order_includes_limit_and_stop_limit(self) -> None:
        req = OrderRequest(
            direction=OrderDirection.BUY,
            isin="US67066G1040",
            exchange="NAD",
            model=OrderModel.ONE_CANCELS_THE_OTHER,
            units=1.0,
            limit=135.0,
            stop_limit=160.0,
        )
        payload = req.model_dump(by_alias=True, exclude_none=True)
        assert "limit" in payload
        assert "stopLimit" in payload

    def test_optional_fields_excluded_when_none(self) -> None:
        req = OrderRequest(**_market_order_kwargs())
        payload = req.model_dump(by_alias=True, exclude_none=True)
        assert "limit" not in payload
        assert "stopLimit" not in payload
        assert "validityType" not in payload

    def test_validity_and_custody_fields(self) -> None:
        req = OrderRequest(
            direction=OrderDirection.SELL,
            isin="US67066G1040",
            exchange="NAD",
            model=OrderModel.MARKET,
            units=1.0,
            validity_type=ValidityType.GOOD_FOR_THE_DAY,
            custody_country="DE",
            account_number="ACC-1",
        )
        payload = req.model_dump(by_alias=True, exclude_none=True)
        assert payload["validityType"] == "GOOD_FOR_THE_DAY"
        assert payload["custodyCountry"] == "DE"
        assert payload["accountNumber"] == "ACC-1"

    def test_rejects_missing_required_fields(self) -> None:
        with pytest.raises(ValidationError):
            OrderRequest.model_validate({"direction": "BUY", "isin": "X"})

    def test_limit_order_requires_limit(self) -> None:
        with pytest.raises(ValidationError, match="limit is required"):
            OrderRequest(
                direction=OrderDirection.BUY,
                isin="US67066G1040",
                exchange="NAD",
                model=OrderModel.LIMIT,
                units=1.0,
            )

    def test_stop_limit_order_requires_stop_limit(self) -> None:
        with pytest.raises(ValidationError, match="stop_limit is required"):
            OrderRequest(
                direction=OrderDirection.BUY,
                isin="US67066G1040",
                exchange="NAD",
                model=OrderModel.STOP_LIMIT,
                units=1.0,
            )

    def test_trailing_stop_loss_requires_trailing_stop(self) -> None:
        with pytest.raises(ValidationError, match="trailing_stop is required"):
            OrderRequest(
                direction=OrderDirection.BUY,
                isin="US67066G1040",
                exchange="NAD",
                model=OrderModel.TRAILING_STOP_LOSS,
                units=1.0,
                trailing_stop_type=TrailingStopType.ABSOLUTE,
            )

    def test_trailing_stop_loss_requires_trailing_stop_type(self) -> None:
        with pytest.raises(ValidationError, match="trailing_stop_type is required"):
            OrderRequest(
                direction=OrderDirection.BUY,
                isin="US67066G1040",
                exchange="NAD",
                model=OrderModel.TRAILING_STOP_LOSS,
                units=1.0,
                trailing_stop=10.0,
            )

    def test_oco_requires_limit(self) -> None:
        with pytest.raises(ValidationError, match="limit is required"):
            OrderRequest(
                direction=OrderDirection.BUY,
                isin="US67066G1040",
                exchange="NAD",
                model=OrderModel.ONE_CANCELS_THE_OTHER,
                units=1.0,
                stop_limit=160.0,
            )

    def test_oco_requires_stop_limit(self) -> None:
        with pytest.raises(ValidationError, match="stop_limit is required"):
            OrderRequest(
                direction=OrderDirection.BUY,
                isin="US67066G1040",
                exchange="NAD",
                model=OrderModel.ONE_CANCELS_THE_OTHER,
                units=1.0,
                limit=135.0,
            )

    def test_stop_market_requires_stop_limit(self) -> None:
        # The sandbox vendor rejects a STOP_MARKET calculate without a stop
        # price ("stopLimit is required if model is STOP_MARKET or
        # STOP_LIMIT"); the SDK enforces the same contract before the wire.
        with pytest.raises(ValidationError, match="stop_limit is required"):
            OrderRequest(
                direction=OrderDirection.BUY,
                isin="US67066G1040",
                exchange="NAD",
                model=OrderModel.STOP_MARKET,
                units=1.0,
            )

    def test_stop_market_includes_stop_limit(self) -> None:
        req = OrderRequest(
            direction=OrderDirection.BUY,
            isin="US67066G1040",
            exchange="NAD",
            model=OrderModel.STOP_MARKET,
            units=1.0,
            stop_limit=200.0,
        )
        payload = req.model_dump(by_alias=True, exclude_none=True)
        assert payload == {
            "direction": "BUY",
            "isin": "US67066G1040",
            "exchange": "NAD",
            "model": "STOP_MARKET",
            "units": 1.0,
            "stopLimit": 200.0,
        }
        assert "limit" not in payload


# ---------------------------------------------------------------------------
# RealtimeOrderRequest
# ---------------------------------------------------------------------------


class TestRealtimeOrderRequest:
    """RealtimeOrderRequest is a slimmer request for realtime calculation."""

    def test_serializes_required_fields(self) -> None:
        req = RealtimeOrderRequest(
            direction=OrderDirection.BUY,
            isin="US67066G1040",
            exchange="NAD",
            units=5.0,
        )
        payload = req.model_dump(by_alias=True, exclude_none=True)
        assert payload == {
            "direction": "BUY",
            "isin": "US67066G1040",
            "exchange": "NAD",
            "units": 5.0,
        }

    def test_includes_custody_country_when_set(self) -> None:
        req = RealtimeOrderRequest(
            direction=OrderDirection.SELL,
            isin="US67066G1040",
            exchange="NAD",
            units=1.0,
            custody_country="DE",
        )
        payload = req.model_dump(by_alias=True, exclude_none=True)
        assert payload["custodyCountry"] == "DE"

    def test_rejects_missing_required_fields(self) -> None:
        with pytest.raises(ValidationError):
            RealtimeOrderRequest.model_validate({"direction": "BUY"})

    def test_serializes_model_quote_when_set(self) -> None:
        req = RealtimeOrderRequest(
            direction=OrderDirection.BUY,
            isin="US67066G1040",
            exchange="NAD",
            units=5.0,
            model=OrderModel.QUOTE,
        )
        payload = req.model_dump_json(by_alias=True, exclude_none=True)
        assert '"model": "QUOTE"' in payload or '"model":"QUOTE"' in payload

    def test_omits_model_key_when_none(self) -> None:
        req = RealtimeOrderRequest(
            direction=OrderDirection.BUY,
            isin="US67066G1040",
            exchange="NAD",
            units=5.0,
        )
        payload = req.model_dump_json(by_alias=True, exclude_none=True)
        assert "model" not in payload


# ---------------------------------------------------------------------------
# Fee
# ---------------------------------------------------------------------------


class TestFee:
    """Fee deserializes the fee breakdown from a calculation response."""

    def test_deserializes_full_response(self) -> None:
        fee = Fee.model_validate(_fee_json())
        assert fee.included_in_amount is True
        assert fee.fee_type_label == "Transaction Fee"
        assert fee.fee_in_payment_currency == "1.50"
        assert fee.export_type == "EX_ANTE"

    def test_all_fields_optional(self) -> None:
        fee = Fee.model_validate({})
        assert fee.included_in_amount is None
        assert fee.fee_type_id is None

    def test_round_trip_serialization(self) -> None:
        fee = Fee.model_validate(_fee_json())
        raw = fee.model_dump(by_alias=True, exclude_none=True)
        restored = Fee.model_validate(raw)
        assert restored == fee


# ---------------------------------------------------------------------------
# CalculatedOrder
# ---------------------------------------------------------------------------


class TestCalculatedOrder:
    """CalculatedOrder deserializes the calculate-order response body."""

    def test_deserializes_full_response(self) -> None:
        co = CalculatedOrder.model_validate(_calculated_order_json())
        assert co.order_type == OrderModel.MARKET
        assert co.buying_power == "10000.00"
        assert co.isin == "US67066G1040"
        assert co.transaction_direction == OrderDirection.BUY
        assert co.validity == ValidityType.GOOD_FOR_THE_DAY
        assert co.quotation == AssetQuotation.UNIT
        assert co.instrument_type == InstrumentType.SHARE
        assert co.total_fee == "1.50"

    def test_required_fields_enforced(self) -> None:
        with pytest.raises(ValidationError):
            CalculatedOrder.model_validate({"isin": "X"})

    def test_optional_monetary_fields_default_to_none(self) -> None:
        minimal = {
            "orderType": "MARKET",
            "buyingPower": "0",
            "isin": "X",
            "securityIdentifier": "S",
            "depotNumber": "D",
            "accountNumberForPayment": "A",
            "exchange": "E",
            "transactionDirection": "BUY",
            "exanteRequestid": "R",
            "validity": "GOOD_FOR_THE_DAY",
            "quotation": "UNIT",
            "custodyCountry": "DE",
            "tradeCurrency": "EUR",
            "numbers": 1.0,
        }
        co = CalculatedOrder.model_validate(minimal)
        assert co.total_fee is None
        assert co.settle_amount is None
        assert co.limit is None

    def test_trailing_stop_fields(self) -> None:
        raw = _calculated_order_json()
        raw["trailingStop"] = 10.0
        raw["trailingStopType"] = "ABSOLUTE"
        co = CalculatedOrder.model_validate(raw)
        assert co.trailing_stop_type == TrailingStopType.ABSOLUTE

    def test_round_trip_serialization(self) -> None:
        co = CalculatedOrder.model_validate(_calculated_order_json())
        raw = co.model_dump(by_alias=True, exclude_none=True)
        restored = CalculatedOrder.model_validate(raw)
        assert restored == co

    def test_exante_request_id_alias_casing(self) -> None:
        raw = _calculated_order_json()
        co = CalculatedOrder.model_validate(raw)
        payload = co.model_dump(by_alias=True)
        assert "exanteRequestid" in payload


# ---------------------------------------------------------------------------
# CalculationResponse
# ---------------------------------------------------------------------------


class TestCalculationResponse:
    """CalculationResponse wraps CalculatedOrder + fees."""

    @pytest.mark.parametrize(
        ("model_cls", "order_json_fn", "inner_cls"),
        [
            (CalculationResponse, _calculated_order_json, CalculatedOrder),
            (
                CalculationRealtimeResponse,
                _calculated_realtime_order_json,
                CalculatedRealtimeOrder,
            ),
        ],
    )
    def test_deserializes_with_fees(
        self,
        model_cls,
        order_json_fn,
        inner_cls,
    ) -> None:
        raw = {"orderData": order_json_fn(), "fees": [_fee_json()]}
        resp = model_cls.model_validate(raw)
        assert isinstance(resp.order_data, inner_cls)
        assert len(resp.fees) == 1
        assert isinstance(resp.fees[0], Fee)

    @pytest.mark.parametrize(
        ("model_cls", "order_json_fn"),
        [
            (CalculationResponse, _calculated_order_json),
            (CalculationRealtimeResponse, _calculated_realtime_order_json),
        ],
    )
    def test_fees_default_to_empty_list(self, model_cls, order_json_fn) -> None:
        raw = {"orderData": order_json_fn()}
        resp = model_cls.model_validate(raw)
        assert resp.fees == []

    @pytest.mark.parametrize(
        "model_cls",
        [CalculationResponse, CalculationRealtimeResponse],
    )
    def test_required_order_data(self, model_cls) -> None:
        with pytest.raises(ValidationError):
            model_cls.model_validate({"fees": []})


# ---------------------------------------------------------------------------
# CalculatedRealtimeOrder
# ---------------------------------------------------------------------------


class TestCalculatedRealtimeOrder:
    """CalculatedRealtimeOrder deserializes the realtime calculation response."""

    def test_deserializes_full_response(self) -> None:
        cro = CalculatedRealtimeOrder.model_validate(_calculated_realtime_order_json())
        assert cro.depot_number == "D-1"
        assert cro.isin == "US67066G1040"
        assert cro.buying_power == "10000.00"
        assert cro.quotation == AssetQuotation.UNIT

    def test_required_fields_enforced(self) -> None:
        with pytest.raises(ValidationError):
            CalculatedRealtimeOrder.model_validate({"isin": "X"})

    @pytest.mark.parametrize(
        "omitted_field",
        [
            pytest.param("transactionNumber", id="transactionNumber"),
            pytest.param("numbers", id="numbers"),
            pytest.param("realtimePrice", id="realtimePrice"),
            pytest.param("quotation", id="quotation"),
        ],
    )
    def test_rejects_missing_tightened_field(self, omitted_field: str) -> None:
        raw = _calculated_realtime_order_json()
        raw.pop(omitted_field)
        with pytest.raises(ValidationError, match=omitted_field):
            CalculatedRealtimeOrder.model_validate(raw)

    def test_optional_fields_default_to_none(self) -> None:
        minimal = {
            "depotNumber": "D",
            "accountNumberForPayment": "A",
            "transactionDirection": "BUY",
            "isin": "X",
            "securityIdentifier": "S",
            "custodyCountry": "DE",
            "exchange": "E",
            "tradeCurrency": "EUR",
            "exanteRequestid": "R",
            "buyingPower": "0",
            "transactionNumber": "T",
            "numbers": 1.0,
            "realtimePrice": 100.0,
            "quotation": "UNIT",
        }
        cro = CalculatedRealtimeOrder.model_validate(minimal)
        assert cro.total_fee is None
        assert cro.payment_currency is None

    def test_exante_request_id_alias_casing(self) -> None:
        raw = _calculated_realtime_order_json()
        cro = CalculatedRealtimeOrder.model_validate(raw)
        payload = cro.model_dump(by_alias=True)
        assert "exanteRequestid" in payload


# ---------------------------------------------------------------------------
# CalculatedOrderRequest / CalculatedRealtimeOrderRequest
# ---------------------------------------------------------------------------


class TestCreateEndpointWrappers:
    """CalculatedOrderRequest and CalculatedRealtimeOrderRequest wrappers."""

    @pytest.mark.parametrize(
        ("model_cls", "order_json_fn", "inner_cls"),
        [
            (CalculatedOrderRequest, _calculated_order_json, CalculatedOrder),
            (
                CalculatedRealtimeOrderRequest,
                _calculated_realtime_order_json,
                CalculatedRealtimeOrder,
            ),
        ],
    )
    def test_wraps_order_data(
        self,
        model_cls,
        order_json_fn,
        inner_cls,
    ) -> None:
        raw = {"orderData": order_json_fn()}
        wrapper = model_cls.model_validate(raw)
        assert isinstance(wrapper.order_data, inner_cls)

    @pytest.mark.parametrize(
        ("model_cls", "order_json_fn"),
        [
            (CalculatedOrderRequest, _calculated_order_json),
            (CalculatedRealtimeOrderRequest, _calculated_realtime_order_json),
        ],
    )
    def test_serializes_to_camel_case(self, model_cls, order_json_fn) -> None:
        raw = {"orderData": order_json_fn()}
        wrapper = model_cls.model_validate(raw)
        payload = wrapper.model_dump(by_alias=True, exclude_none=True)
        assert "orderData" in payload

    def test_realtime_includes_optional_customer_id(self) -> None:
        raw = {
            "orderData": _calculated_realtime_order_json(),
            "customerId": "CUST-1",
        }
        crr = CalculatedRealtimeOrderRequest.model_validate(raw)
        assert crr.customer_id == "CUST-1"

    def test_realtime_customer_id_defaults_to_none(self) -> None:
        raw = {"orderData": _calculated_realtime_order_json()}
        crr = CalculatedRealtimeOrderRequest.model_validate(raw)
        assert crr.customer_id is None


# ---------------------------------------------------------------------------
# Order
# ---------------------------------------------------------------------------


class TestOrder:
    """Order model handles full order data with partial execution support."""

    def test_deserializes_full_response(self) -> None:
        order = Order.model_validate(_order_json())
        assert order.id == 12345
        assert order.number == "ORD-001"
        assert order.asset_name == "Nvidia Corp."
        assert order.direction == OrderDirection.BUY
        assert order.model == OrderModel.MARKET
        assert order.status == OrderState.OPEN
        assert order.is_cancellable is True
        assert order.is_modifiable is False
        assert order.trade_currency == "EUR"

    def test_required_fields_enforced(self) -> None:
        with pytest.raises(ValidationError):
            Order.model_validate({"id": 1, "number": "X"})

    def test_optional_fields_default_to_none(self) -> None:
        order = Order.model_validate(_order_json())
        assert order.limit is None
        assert order.stop_limit is None
        assert order.execution_price is None
        assert order.status_detail is None

    def test_executed_order_with_execution_fields(self) -> None:
        raw = _order_json()
        raw["status"] = "EXECUTED"
        raw["executionPrice"] = 136.5
        raw["executionDateTime"] = "2026-04-01T10:05:00Z"
        order = Order.model_validate(raw)
        assert order.status == OrderState.EXECUTED
        assert order.execution_date_time == "2026-04-01T10:05:00Z"

    def test_cancellation_requested_status_detail(self) -> None:
        raw = _order_json()
        raw["statusDetail"] = "CANCELLATION_REQUESTED"
        order = Order.model_validate(raw)
        assert order.status_detail == StatusDetail.CANCELLATION_REQUESTED

    def test_trailing_stop_loss_order_fields(self) -> None:
        raw = _order_json()
        raw["model"] = "TRAILING_STOP_LOSS"
        raw["trailingStop"] = 10.0
        raw["trailingStopType"] = "ABSOLUTE"
        raw["stopLimitPriceTrailed"] = 125.0
        order = Order.model_validate(raw)
        assert order.trailing_stop_type == TrailingStopType.ABSOLUTE

    def test_quote_order_model(self) -> None:
        raw = _order_json()
        raw["model"] = "QUOTE"
        order = Order.model_validate(raw)
        assert order.model == OrderModel.QUOTE

    def test_partial_execution_orders(self) -> None:
        child = _order_json()
        child["id"] = 12346
        child["number"] = "ORD-001-1"
        raw = _order_json()
        raw["partialExecution"] = True
        raw["partialExecutionNumber"] = 1
        raw["sumOfPartialExecutions"] = 2
        raw["partialExecutionOrders"] = [child]
        order = Order.model_validate(raw)
        assert order.partial_execution is True
        assert len(order.partial_execution_orders) == 1
        assert order.partial_execution_orders[0].number == "ORD-001-1"

    def test_empty_partial_execution_orders_default(self) -> None:
        order = Order.model_validate(_order_json())
        assert order.partial_execution_orders == []

    def test_round_trip_serialization(self) -> None:
        order = Order.model_validate(_order_json())
        raw = order.model_dump(by_alias=True, exclude_none=True)
        restored = Order.model_validate(raw)
        assert restored == order


# ---------------------------------------------------------------------------
# Orders (paginated)
# ---------------------------------------------------------------------------


class TestOrders:
    """Orders wraps a paginated list of Order items."""

    def test_deserializes_paginated_response(self) -> None:
        raw = {
            "items": [_order_json()],
            "size": 1,
            "total": 42,
        }
        orders = Orders.model_validate(raw)
        assert len(orders.items) == 1
        assert isinstance(orders.items[0], Order)
        assert orders.size == 1
        assert orders.total == 42

    def test_deserializes_without_total(self) -> None:
        raw = {
            "items": [_order_json()],
            "size": 1,
        }
        orders = Orders.model_validate(raw)
        assert orders.total is None
        assert orders.size == 1
        assert len(orders.items) == 1

    def test_empty_items(self) -> None:
        raw = {"items": [], "size": 0, "total": 0}
        orders = Orders.model_validate(raw)
        assert orders.items == []


def test_orders_v1_has_no_summaries_field() -> None:
    # given / when
    from smartbroker_plus_sdk import Orders

    # then
    assert "partial_execution_summaries" not in Orders.model_fields


def test_orders_v2_decodes_partial_execution_summaries() -> None:
    # given
    from smartbroker_plus_sdk import OrdersV2

    body = {
        "items": [],
        "size": 0,
        "total": 0,
        "partialExecutionSummaries": {
            "7654321": {
                "id": 1,
                "number": "7654321",
                "isin": "US67066G1040",
                "assetName": "NVIDIA Corp.",
                "direction": "BUY",
                "exchange": "EDG",
                "units": 1.0,
                "model": "MARKET",
                "isCancellable": False,
                "isModifiable": False,
                "creationDateTime": "2025-07-15T13:44:32",
                "tradeCurrency": "EUR",
            }
        },
    }

    # when
    parsed = OrdersV2.model_validate(body)

    # then
    assert parsed.partial_execution_summaries is not None
    assert parsed.partial_execution_summaries["7654321"].number == "7654321"


class TestOrdersV2:
    """OrdersV2 carries partial-execution summaries; V1 Orders does not."""

    def test_partial_execution_summaries(self) -> None:
        from smartbroker_plus_sdk import OrdersV2

        raw = {
            "items": [_order_json()],
            "partialExecutionSummaries": {"ORD-001": _order_json()},
            "size": 1,
            "total": 1,
        }
        orders = OrdersV2.model_validate(raw)
        assert orders.partial_execution_summaries is not None
        assert "ORD-001" in orders.partial_execution_summaries
        assert isinstance(orders.partial_execution_summaries["ORD-001"], Order)

    def test_partial_execution_summaries_defaults_to_none(self) -> None:
        from smartbroker_plus_sdk import OrdersV2

        raw = {"items": [], "size": 0, "total": 0}
        orders = OrdersV2.model_validate(raw)
        assert orders.partial_execution_summaries is None


# ---------------------------------------------------------------------------
# TestCalculationResponseFromCorpus
# ---------------------------------------------------------------------------


class TestCalculationResponseFromCorpus:
    """CalculationResponse deserializes real captured sandbox responses."""

    @pytest.mark.parametrize(
        "order_model",
        [
            "market/buy",
            "limit/buy",
            "limit/sell",
            "stop_market/buy",
            "stop_loss/sell",
            "stop_limit/sell",
            "oco/sell",
            "trailing_stop_loss/sell",
        ],
    )
    def test_calculation_response_deserializes_from_corpus(
        self, order_model: str
    ) -> None:
        fixture_path = (
            Path(__file__).resolve().parents[2]
            / "docs"
            / "api_official"
            / "captured_responses"
            / order_model
            / "POST_calculate.json"
        )
        payload = json.loads(fixture_path.read_text(encoding="utf-8"))

        response = CalculationResponse.model_validate(payload)

        assert response.order_data is not None

    def test_trailing_stop_type_real_value_preserved(self) -> None:
        fixture_path = (
            Path(__file__).resolve().parents[2]
            / "docs"
            / "api_official"
            / "captured_responses"
            / "market"
            / "buy"
            / "POST_calculate.json"
        )
        payload = json.loads(fixture_path.read_text(encoding="utf-8"))
        payload["orderData"]["trailingStopType"] = "PERCENTAGE"

        response = CalculationResponse.model_validate(payload)

        from smartbroker_plus_sdk import TrailingStopType as _TST

        assert response.order_data.trailing_stop_type is _TST.PERCENTAGE

    def test_trailing_stop_type_unknown_value_still_rejected(self) -> None:
        fixture_path = (
            Path(__file__).resolve().parents[2]
            / "docs"
            / "api_official"
            / "captured_responses"
            / "market"
            / "buy"
            / "POST_calculate.json"
        )
        payload = json.loads(fixture_path.read_text(encoding="utf-8"))
        payload["orderData"]["trailingStopType"] = "BOGUS"

        with pytest.raises(ValidationError):
            CalculationResponse.model_validate(payload)

    def test_order_deserializes_from_the_lean_realtime_place_corpus(self) -> None:
        """``place_realtime`` returns a lean Order missing four list/get fields.

        The realtime-create endpoint omits ``assetQuotation``,
        ``instrumentType``, ``status`` and ``validityType``; the model
        keeps them optional so the corpus (observed reality) parses.
        """
        fixture_path = (
            Path(__file__).resolve().parents[2]
            / "docs"
            / "api_official"
            / "captured_responses"
            / "quote"
            / "buy"
            / "POST_place.json"
        )
        payload = json.loads(fixture_path.read_text(encoding="utf-8"))

        order = Order.model_validate(payload)

        assert order.asset_quotation is None
        assert order.instrument_type is None
        assert order.status is None
        assert order.validity_type is None
        assert order.id and order.number


class TestOrdersV2FromCorpus:
    """The V2 portfolio-scoped order list parses from the committed corpus.

    Network-free guard for ``orders_v2/<scope>/GET_orders_<scope>.json``:
    the V2 list carries ``partialExecutionSummaries`` as a separate field,
    and the committed fixture must keep decoding into ``OrdersV2`` with that
    field present (empty until a partial fill is provoked — see the corpus
    README Known Absence).
    """

    def _fixture_path(self, scope: str) -> Path:
        return (
            Path(__file__).resolve().parents[2]
            / "docs"
            / "api_official"
            / "captured_responses"
            / "orders_v2"
            / scope
            / f"GET_orders_{scope}.json"
        )

    def test_executed_list_decodes_with_partial_execution_summaries_present(
        self,
    ) -> None:
        from smartbroker_plus_sdk import OrdersV2

        payload = json.loads(self._fixture_path("executed").read_text(encoding="utf-8"))

        orders = OrdersV2.model_validate(payload)

        assert "partialExecutionSummaries" in payload
        # Present as captured — populated map is a documented Known Absence.
        assert orders.partial_execution_summaries is None or isinstance(
            orders.partial_execution_summaries, dict
        )
        assert orders.size == len(orders.items)
        assert orders.total is not None and orders.total >= 0
