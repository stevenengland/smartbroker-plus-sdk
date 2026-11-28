"""Tests for ``client.orders.calculate`` and ``client.orders.calculate_realtime``."""

from typing import Optional

import pytest
from pydantic import ValidationError as PydanticValidationError

from smartbroker_plus_sdk import (
    CalculationRealtimeResponse,
    CalculationResponse,
    OrderDirection,
    OrderModel,
    OrderRequest,
    RealtimeOrderRequest,
    TrailingStopType,
)
from smartbroker_plus_sdk.exceptions import (
    InvalidLimitStepError,
    NotFoundError,
    PennyStockLimitRequiredError,
    StopLimitTooLowError,
)
from tests._fake_broker import (
    FakeBroker,
)
from tests._public_client import (
    async_wire_client,
    wire_client,
)
from tests._wire_shapes import (
    calculation_json,
    problem_body,
    realtime_calculation_json,
)
from tests.resources._sent import (
    assert_sent_once,
)

_PORTFOLIO = "P-1"
_ISIN = "DE0007100000"
_EXCHANGE = "GETTEX"
_REALTIME_EXCHANGE = "EDG"
_REALTIME_SELL_ISIN = "US0378331005"
_CUSTODY_COUNTRY = "DE"
_UNITS = 10.0
_BASIC_PATH = f"/b2b/api/v1/portfolios/{_PORTFOLIO}/orders/calculate/basic"
_REALTIME_PATH = f"/b2b/api/v1/portfolios/{_PORTFOLIO}/orders/calculate/realtime"


# The API derives the custody country for a BUY and requires it for a SELL,
# so each direction carries its own request value and expected payload keys.
_DIRECTION_CASES = (
    pytest.param(OrderDirection.BUY, None, {}, id="buy"),
    pytest.param(
        OrderDirection.SELL,
        _CUSTODY_COUNTRY,
        {"custodyCountry": _CUSTODY_COUNTRY},
        id="sell",
    ),
)


def _serving(path: str, body: object, status: int = 200) -> FakeBroker:
    broker = FakeBroker()
    broker.on("POST", path, status=status, json=body)
    return broker


# ---------------------------------------------------------------------------
# Basic calculate — sync
# ---------------------------------------------------------------------------


class TestCalculateBasicSync:
    """Basic-calculate facade, sync path."""

    @pytest.mark.parametrize(
        ("direction", "custody_country", "custody_payload"), _DIRECTION_CASES
    )
    def test_market_dispatches_to_basic_path(
        self,
        direction: OrderDirection,
        custody_country: Optional[str],
        custody_payload: dict[str, object],
    ) -> None:
        payload: dict[str, object] = {
            "direction": direction.value,
            "isin": _ISIN,
            "exchange": _EXCHANGE,
            "model": "MARKET",
            "units": _UNITS,
            **custody_payload,
        }
        broker = _serving(_BASIC_PATH, calculation_json())

        result = wire_client(broker).orders.calculate(
            _PORTFOLIO,
            OrderRequest(
                direction=direction,
                custody_country=custody_country,
                isin=_ISIN,
                exchange=_EXCHANGE,
                model=OrderModel.MARKET,
                units=_UNITS,
            ),
        )

        assert isinstance(result, CalculationResponse)
        assert_sent_once(broker, "POST", _BASIC_PATH, json=payload)

    @pytest.mark.parametrize(
        ("direction", "custody_country", "custody_payload"), _DIRECTION_CASES
    )
    def test_limit_dispatches_with_limit(
        self,
        direction: OrderDirection,
        custody_country: Optional[str],
        custody_payload: dict[str, object],
    ) -> None:
        payload: dict[str, object] = {
            "direction": direction.value,
            "isin": _ISIN,
            "exchange": _EXCHANGE,
            "model": "LIMIT",
            "units": _UNITS,
            "limit": 135.0,
            **custody_payload,
        }
        broker = _serving(_BASIC_PATH, calculation_json())

        result = wire_client(broker).orders.calculate(
            _PORTFOLIO,
            OrderRequest(
                direction=direction,
                custody_country=custody_country,
                isin=_ISIN,
                exchange=_EXCHANGE,
                model=OrderModel.LIMIT,
                units=_UNITS,
                limit=135.0,
            ),
        )

        assert isinstance(result, CalculationResponse)
        assert_sent_once(broker, "POST", _BASIC_PATH, json=payload)

    @pytest.mark.parametrize(
        ("direction", "custody_country", "custody_payload"), _DIRECTION_CASES
    )
    def test_stop_limit_dispatches_with_stop_limit(
        self,
        direction: OrderDirection,
        custody_country: Optional[str],
        custody_payload: dict[str, object],
    ) -> None:
        payload: dict[str, object] = {
            "direction": direction.value,
            "isin": _ISIN,
            "exchange": _EXCHANGE,
            "model": "STOP_LIMIT",
            "units": _UNITS,
            "stopLimit": 120.0,
            **custody_payload,
        }
        broker = _serving(_BASIC_PATH, calculation_json())

        result = wire_client(broker).orders.calculate(
            _PORTFOLIO,
            OrderRequest(
                direction=direction,
                custody_country=custody_country,
                isin=_ISIN,
                exchange=_EXCHANGE,
                model=OrderModel.STOP_LIMIT,
                units=_UNITS,
                stop_limit=120.0,
            ),
        )

        assert isinstance(result, CalculationResponse)
        assert_sent_once(broker, "POST", _BASIC_PATH, json=payload)

    def test_trailing_stop_loss_sell_dispatches_with_canonical_values(self) -> None:
        payload: dict[str, object] = {
            "direction": "SELL",
            "isin": _ISIN,
            "exchange": _EXCHANGE,
            "model": "TRAILING_STOP_LOSS",
            "units": 2.0,
            "trailingStop": 10.0,
            "trailingStopType": "ABSOLUTE",
            "stopLimit": 15.0,
            "custodyCountry": _CUSTODY_COUNTRY,
        }
        broker = _serving(_BASIC_PATH, calculation_json())

        result = wire_client(broker).orders.calculate(
            _PORTFOLIO,
            OrderRequest(
                direction=OrderDirection.SELL,
                isin=_ISIN,
                exchange=_EXCHANGE,
                model=OrderModel.TRAILING_STOP_LOSS,
                units=2.0,
                trailing_stop=10.0,
                trailing_stop_type=TrailingStopType.ABSOLUTE,
                stop_limit=15.0,
                custody_country=_CUSTODY_COUNTRY,
            ),
        )

        assert isinstance(result, CalculationResponse)
        assert_sent_once(broker, "POST", _BASIC_PATH, json=payload)

    def test_oco_dispatches_with_limit_and_stop_limit(self) -> None:
        payload: dict[str, object] = {
            "direction": "BUY",
            "isin": _ISIN,
            "exchange": _EXCHANGE,
            "model": "ONE_CANCELS_THE_OTHER",
            "units": _UNITS,
            "limit": 135.0,
            "stopLimit": 160.0,
        }
        broker = _serving(_BASIC_PATH, calculation_json())

        result = wire_client(broker).orders.calculate(
            _PORTFOLIO,
            OrderRequest(
                direction=OrderDirection.BUY,
                isin=_ISIN,
                exchange=_EXCHANGE,
                model=OrderModel.ONE_CANCELS_THE_OTHER,
                units=_UNITS,
                limit=135.0,
                stop_limit=160.0,
            ),
        )

        assert isinstance(result, CalculationResponse)
        assert_sent_once(broker, "POST", _BASIC_PATH, json=payload)

    def test_quote_dispatches(self) -> None:
        payload: dict[str, object] = {
            "direction": "BUY",
            "isin": _ISIN,
            "exchange": _EXCHANGE,
            "model": "QUOTE",
            "units": _UNITS,
        }
        broker = _serving(_BASIC_PATH, calculation_json())

        result = wire_client(broker).orders.calculate(
            _PORTFOLIO,
            OrderRequest(
                direction=OrderDirection.BUY,
                isin=_ISIN,
                exchange=_EXCHANGE,
                model=OrderModel.QUOTE,
                units=_UNITS,
            ),
        )

        assert isinstance(result, CalculationResponse)
        assert_sent_once(broker, "POST", _BASIC_PATH, json=payload)


# ---------------------------------------------------------------------------
# Basic calculate — async
# ---------------------------------------------------------------------------


class TestCalculateBasicAsync:
    """Async parity for basic-calculate cases."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("direction", "custody_country", "custody_payload"), _DIRECTION_CASES
    )
    async def test_market_dispatches_async(
        self,
        direction: OrderDirection,
        custody_country: Optional[str],
        custody_payload: dict[str, object],
    ) -> None:
        payload: dict[str, object] = {
            "direction": direction.value,
            "isin": _ISIN,
            "exchange": _EXCHANGE,
            "model": "MARKET",
            "units": _UNITS,
            **custody_payload,
        }
        broker = _serving(_BASIC_PATH, calculation_json())

        result = await async_wire_client(broker).orders.calculate(
            _PORTFOLIO,
            OrderRequest(
                direction=direction,
                custody_country=custody_country,
                isin=_ISIN,
                exchange=_EXCHANGE,
                model=OrderModel.MARKET,
                units=_UNITS,
            ),
        )

        assert isinstance(result, CalculationResponse)
        assert_sent_once(broker, "POST", _BASIC_PATH, json=payload)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("direction", "custody_country", "custody_payload"), _DIRECTION_CASES
    )
    async def test_limit_dispatches_async(
        self,
        direction: OrderDirection,
        custody_country: Optional[str],
        custody_payload: dict[str, object],
    ) -> None:
        payload: dict[str, object] = {
            "direction": direction.value,
            "isin": _ISIN,
            "exchange": _EXCHANGE,
            "model": "LIMIT",
            "units": _UNITS,
            "limit": 135.0,
            **custody_payload,
        }
        broker = _serving(_BASIC_PATH, calculation_json())

        result = await async_wire_client(broker).orders.calculate(
            _PORTFOLIO,
            OrderRequest(
                direction=direction,
                custody_country=custody_country,
                isin=_ISIN,
                exchange=_EXCHANGE,
                model=OrderModel.LIMIT,
                units=_UNITS,
                limit=135.0,
            ),
        )

        assert isinstance(result, CalculationResponse)
        assert_sent_once(broker, "POST", _BASIC_PATH, json=payload)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("direction", "custody_country", "custody_payload"), _DIRECTION_CASES
    )
    async def test_stop_limit_dispatches_async(
        self,
        direction: OrderDirection,
        custody_country: Optional[str],
        custody_payload: dict[str, object],
    ) -> None:
        payload: dict[str, object] = {
            "direction": direction.value,
            "isin": _ISIN,
            "exchange": _EXCHANGE,
            "model": "STOP_LIMIT",
            "units": _UNITS,
            "stopLimit": 120.0,
            **custody_payload,
        }
        broker = _serving(_BASIC_PATH, calculation_json())

        result = await async_wire_client(broker).orders.calculate(
            _PORTFOLIO,
            OrderRequest(
                direction=direction,
                custody_country=custody_country,
                isin=_ISIN,
                exchange=_EXCHANGE,
                model=OrderModel.STOP_LIMIT,
                units=_UNITS,
                stop_limit=120.0,
            ),
        )

        assert isinstance(result, CalculationResponse)
        assert_sent_once(broker, "POST", _BASIC_PATH, json=payload)

    @pytest.mark.asyncio
    async def test_trailing_stop_loss_sell_dispatches_async(self) -> None:
        payload: dict[str, object] = {
            "direction": "SELL",
            "isin": _ISIN,
            "exchange": _EXCHANGE,
            "model": "TRAILING_STOP_LOSS",
            "units": 2.0,
            "trailingStop": 10.0,
            "trailingStopType": "ABSOLUTE",
            "stopLimit": 15.0,
            "custodyCountry": _CUSTODY_COUNTRY,
        }
        broker = _serving(_BASIC_PATH, calculation_json())

        result = await async_wire_client(broker).orders.calculate(
            _PORTFOLIO,
            OrderRequest(
                direction=OrderDirection.SELL,
                isin=_ISIN,
                exchange=_EXCHANGE,
                model=OrderModel.TRAILING_STOP_LOSS,
                units=2.0,
                trailing_stop=10.0,
                trailing_stop_type=TrailingStopType.ABSOLUTE,
                stop_limit=15.0,
                custody_country=_CUSTODY_COUNTRY,
            ),
        )

        assert isinstance(result, CalculationResponse)
        assert_sent_once(broker, "POST", _BASIC_PATH, json=payload)

    @pytest.mark.asyncio
    async def test_oco_dispatches_async(self) -> None:
        payload: dict[str, object] = {
            "direction": "BUY",
            "isin": _ISIN,
            "exchange": _EXCHANGE,
            "model": "ONE_CANCELS_THE_OTHER",
            "units": _UNITS,
            "limit": 135.0,
            "stopLimit": 160.0,
        }
        broker = _serving(_BASIC_PATH, calculation_json())

        result = await async_wire_client(broker).orders.calculate(
            _PORTFOLIO,
            OrderRequest(
                direction=OrderDirection.BUY,
                isin=_ISIN,
                exchange=_EXCHANGE,
                model=OrderModel.ONE_CANCELS_THE_OTHER,
                units=_UNITS,
                limit=135.0,
                stop_limit=160.0,
            ),
        )

        assert isinstance(result, CalculationResponse)
        assert_sent_once(broker, "POST", _BASIC_PATH, json=payload)

    @pytest.mark.asyncio
    async def test_quote_dispatches_async(self) -> None:
        payload: dict[str, object] = {
            "direction": "BUY",
            "isin": _ISIN,
            "exchange": _EXCHANGE,
            "model": "QUOTE",
            "units": _UNITS,
        }
        broker = _serving(_BASIC_PATH, calculation_json())

        result = await async_wire_client(broker).orders.calculate(
            _PORTFOLIO,
            OrderRequest(
                direction=OrderDirection.BUY,
                isin=_ISIN,
                exchange=_EXCHANGE,
                model=OrderModel.QUOTE,
                units=_UNITS,
            ),
        )

        assert isinstance(result, CalculationResponse)
        assert_sent_once(broker, "POST", _BASIC_PATH, json=payload)


# ---------------------------------------------------------------------------
# Realtime calculate — sync
# ---------------------------------------------------------------------------


class TestCalculateRealtimeSync:
    """Realtime-calculate facade, sync path."""

    def test_buy_dispatches(self) -> None:
        payload: dict[str, object] = {
            "direction": "BUY",
            "isin": _ISIN,
            "exchange": _REALTIME_EXCHANGE,
            "units": 5.0,
        }
        broker = _serving(_REALTIME_PATH, realtime_calculation_json())

        result = wire_client(broker).orders.calculate_realtime(
            _PORTFOLIO,
            RealtimeOrderRequest(
                direction=OrderDirection.BUY,
                isin=_ISIN,
                exchange=_REALTIME_EXCHANGE,
                units=5.0,
            ),
        )

        assert isinstance(result, CalculationRealtimeResponse)
        assert_sent_once(broker, "POST", _REALTIME_PATH, json=payload)

    def test_sell_with_custody_country_dispatches(self) -> None:
        payload: dict[str, object] = {
            "direction": "SELL",
            "isin": _REALTIME_SELL_ISIN,
            "exchange": _REALTIME_EXCHANGE,
            "units": 5.0,
            "custodyCountry": "DE",
        }
        broker = _serving(_REALTIME_PATH, realtime_calculation_json())

        result = wire_client(broker).orders.calculate_realtime(
            _PORTFOLIO,
            RealtimeOrderRequest(
                direction=OrderDirection.SELL,
                isin=_REALTIME_SELL_ISIN,
                exchange=_REALTIME_EXCHANGE,
                units=5.0,
                custody_country="DE",
            ),
        )

        assert isinstance(result, CalculationRealtimeResponse)
        assert_sent_once(broker, "POST", _REALTIME_PATH, json=payload)


class TestCalculateRealtimeAsync:
    """Async parity for realtime-calculate cases."""

    @pytest.mark.asyncio
    async def test_buy_dispatches_async(self) -> None:
        payload: dict[str, object] = {
            "direction": "BUY",
            "isin": _ISIN,
            "exchange": _REALTIME_EXCHANGE,
            "units": 5.0,
        }
        broker = _serving(_REALTIME_PATH, realtime_calculation_json())

        result = await async_wire_client(broker).orders.calculate_realtime(
            _PORTFOLIO,
            RealtimeOrderRequest(
                direction=OrderDirection.BUY,
                isin=_ISIN,
                exchange=_REALTIME_EXCHANGE,
                units=5.0,
            ),
        )

        assert isinstance(result, CalculationRealtimeResponse)
        assert_sent_once(broker, "POST", _REALTIME_PATH, json=payload)

    @pytest.mark.asyncio
    async def test_sell_with_custody_country_dispatches_async(self) -> None:
        payload: dict[str, object] = {
            "direction": "SELL",
            "isin": _REALTIME_SELL_ISIN,
            "exchange": _REALTIME_EXCHANGE,
            "units": 5.0,
            "custodyCountry": "DE",
        }
        broker = _serving(_REALTIME_PATH, realtime_calculation_json())

        result = await async_wire_client(broker).orders.calculate_realtime(
            _PORTFOLIO,
            RealtimeOrderRequest(
                direction=OrderDirection.SELL,
                isin=_REALTIME_SELL_ISIN,
                exchange=_REALTIME_EXCHANGE,
                units=5.0,
                custody_country="DE",
            ),
        )

        assert isinstance(result, CalculationRealtimeResponse)
        assert_sent_once(broker, "POST", _REALTIME_PATH, json=payload)


class TestCalculateRequestValidation:
    """Per-model validation at the OrderRequest layer."""

    def test_limit_without_limit_raises(self) -> None:
        with pytest.raises(PydanticValidationError):
            OrderRequest(
                direction=OrderDirection.BUY,
                isin=_ISIN,
                exchange=_EXCHANGE,
                model=OrderModel.LIMIT,
                units=_UNITS,
            )

    def test_stop_limit_without_stop_limit_raises(self) -> None:
        with pytest.raises(PydanticValidationError):
            OrderRequest(
                direction=OrderDirection.BUY,
                isin=_ISIN,
                exchange=_EXCHANGE,
                model=OrderModel.STOP_LIMIT,
                units=_UNITS,
            )

    def test_trailing_stop_loss_without_trailing_stop_raises(self) -> None:
        with pytest.raises(PydanticValidationError):
            OrderRequest(
                direction=OrderDirection.SELL,
                isin=_ISIN,
                exchange=_EXCHANGE,
                model=OrderModel.TRAILING_STOP_LOSS,
                units=2.0,
                trailing_stop_type=TrailingStopType.ABSOLUTE,
                stop_limit=15.0,
            )

    def test_trailing_stop_loss_without_trailing_stop_type_raises(self) -> None:
        with pytest.raises(PydanticValidationError):
            OrderRequest(
                direction=OrderDirection.SELL,
                isin=_ISIN,
                exchange=_EXCHANGE,
                model=OrderModel.TRAILING_STOP_LOSS,
                units=2.0,
                trailing_stop=10.0,
                stop_limit=15.0,
            )

    def test_oco_without_limit_raises(self) -> None:
        with pytest.raises(PydanticValidationError):
            OrderRequest(
                direction=OrderDirection.BUY,
                isin=_ISIN,
                exchange=_EXCHANGE,
                model=OrderModel.ONE_CANCELS_THE_OTHER,
                units=_UNITS,
                stop_limit=160.0,
            )

    def test_oco_without_stop_limit_raises(self) -> None:
        with pytest.raises(PydanticValidationError):
            OrderRequest(
                direction=OrderDirection.BUY,
                isin=_ISIN,
                exchange=_EXCHANGE,
                model=OrderModel.ONE_CANCELS_THE_OTHER,
                units=_UNITS,
                limit=135.0,
            )


# ---------------------------------------------------------------------------
# Error mapping
# ---------------------------------------------------------------------------


class TestCalculateErrorMapping:
    """4xx messageKey codes mapped to the correct SDK exception."""

    def test_falselimitstep_raises_invalid_limit_step_error(self) -> None:
        broker = _serving(_BASIC_PATH, problem_body("FALSELIMITSTEP", 422), status=422)

        with pytest.raises(InvalidLimitStepError):
            wire_client(broker).orders.calculate(
                _PORTFOLIO,
                OrderRequest(
                    direction=OrderDirection.BUY,
                    isin=_ISIN,
                    exchange=_EXCHANGE,
                    model=OrderModel.MARKET,
                    units=_UNITS,
                ),
            )

    def test_stoplimit_low_raises_stop_limit_too_low_error(self) -> None:
        broker = _serving(_BASIC_PATH, problem_body("STOPLIMIT_LOW", 422), status=422)

        with pytest.raises(StopLimitTooLowError):
            wire_client(broker).orders.calculate(
                _PORTFOLIO,
                OrderRequest(
                    direction=OrderDirection.SELL,
                    isin=_ISIN,
                    exchange=_EXCHANGE,
                    model=OrderModel.STOP_LIMIT,
                    units=_UNITS,
                    stop_limit=5.0,
                    custody_country=_CUSTODY_COUNTRY,
                ),
            )

    def test_pennystocks_mandatorylimit_raises_penny_stock_limit_required_error(
        self,
    ) -> None:
        broker = _serving(
            _BASIC_PATH, problem_body("PENNYSTOCKS_MANDATORYLIMIT", 400), status=400
        )

        with pytest.raises(PennyStockLimitRequiredError):
            wire_client(broker).orders.calculate(
                _PORTFOLIO,
                OrderRequest(
                    direction=OrderDirection.BUY,
                    isin=_ISIN,
                    exchange=_EXCHANGE,
                    model=OrderModel.MARKET,
                    units=_UNITS,
                ),
            )

    def test_asset_not_found_raises_not_found_error(self) -> None:
        broker = _serving(_BASIC_PATH, problem_body("ASSET_NOT_FOUND", 404), status=404)

        with pytest.raises(NotFoundError):
            wire_client(broker).orders.calculate(
                _PORTFOLIO,
                OrderRequest(
                    direction=OrderDirection.BUY,
                    isin=_ISIN,
                    exchange=_EXCHANGE,
                    model=OrderModel.MARKET,
                    units=_UNITS,
                ),
            )
