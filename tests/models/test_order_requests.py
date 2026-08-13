"""Tests for the order request models sent to the calculate endpoints."""

from typing import TypedDict

import pytest
from pydantic import ValidationError

from smartbroker_plus_sdk import (
    OrderDirection,
    OrderModel,
    OrderRequest,
    RealtimeOrderRequest,
    TrailingStopType,
    ValidityType,
)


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
            custody_country="DE",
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

    def test_undefined_validity_type_is_settable_and_serializes(self) -> None:
        req = OrderRequest(
            **_market_order_kwargs(),
            validity_type=ValidityType.UNDEFINED,
        )
        payload = req.model_dump(by_alias=True, exclude_none=True)
        assert payload["validityType"] == "UNDEFINED"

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

    def test_sell_requires_custody_country(self) -> None:
        with pytest.raises(
            ValidationError, match="custody_country is required for SELL orders"
        ):
            OrderRequest(
                direction=OrderDirection.SELL,
                isin="US67066G1040",
                exchange="NAD",
                model=OrderModel.MARKET,
                units=1.0,
            )

    def test_sell_constructs_with_custody_country(self) -> None:
        req = OrderRequest(
            direction=OrderDirection.SELL,
            isin="US67066G1040",
            exchange="NAD",
            model=OrderModel.MARKET,
            units=1.0,
            custody_country="DE",
        )
        assert req.custody_country == "DE"

    def test_buy_constructs_without_custody_country(self) -> None:
        req = OrderRequest(**_market_order_kwargs())
        assert req.custody_country is None

    def test_sell_serializes_custody_country_and_nothing_else(self) -> None:
        req = OrderRequest(
            direction=OrderDirection.SELL,
            isin="US67066G1040",
            exchange="NAD",
            model=OrderModel.MARKET,
            units=1.0,
            custody_country="DE",
        )
        payload = req.model_dump(by_alias=True, exclude_none=True)
        assert payload == {
            "direction": "SELL",
            "isin": "US67066G1040",
            "exchange": "NAD",
            "model": "MARKET",
            "units": 1.0,
            "custodyCountry": "DE",
        }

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

    def test_sell_requires_custody_country(self) -> None:
        with pytest.raises(
            ValidationError, match="custody_country is required for SELL orders"
        ):
            RealtimeOrderRequest(
                direction=OrderDirection.SELL,
                isin="US67066G1040",
                exchange="NAD",
                units=5.0,
            )

    def test_sell_constructs_with_custody_country_and_no_model(self) -> None:
        req = RealtimeOrderRequest(
            direction=OrderDirection.SELL,
            isin="US67066G1040",
            exchange="NAD",
            units=5.0,
            custody_country="DE",
            model=None,
        )
        assert req.model is None

    def test_buy_constructs_without_custody_country(self) -> None:
        req = RealtimeOrderRequest(
            direction=OrderDirection.BUY,
            isin="US67066G1040",
            exchange="NAD",
            units=5.0,
        )
        assert req.custody_country is None

    def test_sell_serializes_custody_country_and_nothing_else(self) -> None:
        req = RealtimeOrderRequest(
            direction=OrderDirection.SELL,
            isin="US67066G1040",
            exchange="NAD",
            units=5.0,
            custody_country="DE",
        )
        payload = req.model_dump(by_alias=True, exclude_none=True)
        assert payload == {
            "direction": "SELL",
            "isin": "US67066G1040",
            "exchange": "NAD",
            "units": 5.0,
            "custodyCountry": "DE",
        }
