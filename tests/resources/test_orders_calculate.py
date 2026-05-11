"""Tests for Orders.calculate and Orders.calculate_realtime facades.

Exercises internal resource layer; retains internal imports per public-surface
exception rule (see issue #45).
"""

from typing import cast

import httpx
import pytest
from mockito import mock, verify, when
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
from smartbroker_plus_sdk._resources._orders import AsyncOrders
from smartbroker_plus_sdk._resources._orders import Orders as OrdersResource
from smartbroker_plus_sdk._transport._auth_policy import (
    ApiKeyBearerPolicy,
    AsyncApiKeyBearerPolicy,
)
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)
from smartbroker_plus_sdk._transport._two_factor_guard import (
    AsyncTwoFactorGuardedHttpTransport,
    TwoFactorGuardedHttpTransport,
)
from smartbroker_plus_sdk.exceptions import (
    InvalidLimitStepError,
    NotFoundError,
    PennyStockLimitRequiredError,
    StopLimitTooLowError,
)

_API_KEY = "key"
_BEARER = "tok"
_PORTFOLIO = "P-1"
_ISIN = "DE0007100000"
_EXCHANGE = "GETTEX"
_REALTIME_EXCHANGE = "EDG"
_REALTIME_SELL_ISIN = "US0378331005"
_UNITS = 10.0
_BASIC_PATH = f"/b2b/api/v1/portfolios/{_PORTFOLIO}/orders/calculate/basic"
_REALTIME_PATH = f"/b2b/api/v1/portfolios/{_PORTFOLIO}/orders/calculate/realtime"


def _default_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {_BEARER}", "X-API-KEY": _API_KEY}


def _make_response(json_body: object) -> httpx.Response:
    return httpx.Response(
        200, json=json_body, request=httpx.Request("POST", "http://test/")
    )


def _make_error_response(status_code: int, message_key: str) -> httpx.Response:
    return httpx.Response(
        status_code,
        json={"status": status_code, "properties": {"messageKey": message_key}},
        request=httpx.Request("POST", "http://test/"),
    )


def _sync_resource(raw: httpx.Client) -> OrdersResource:
    return OrdersResource(
        HttpTransport(client=raw, auth=ApiKeyBearerPolicy(_API_KEY, _BEARER)),
        http_guard=mock(TwoFactorGuardedHttpTransport),
    )


def _async_resource(raw: httpx.AsyncClient) -> AsyncOrders:
    return AsyncOrders(
        AsyncHttpTransport(client=raw, auth=AsyncApiKeyBearerPolicy(_API_KEY, _BEARER)),
        http_guard=mock(AsyncTwoFactorGuardedHttpTransport),
    )


def _calc_response_json() -> dict[str, object]:
    return {
        "orderData": {
            "orderType": "MARKET",
            "buyingPower": "10000.00",
            "isin": _ISIN,
            "securityIdentifier": "SEC-1",
            "depotNumber": "D-1",
            "accountNumberForPayment": "ACC-1",
            "exchange": _EXCHANGE,
            "transactionDirection": "BUY",
            "exanteRequestid": "req-abc",
            "validity": "GOOD_FOR_THE_DAY",
            "quotation": "UNIT",
            "custodyCountry": "DE",
            "tradeCurrency": "EUR",
            "numbers": _UNITS,
        },
        "fees": [],
    }


def _realtime_calc_response_json() -> dict[str, object]:
    return {
        "orderData": {
            "depotNumber": "D-1",
            "accountNumberForPayment": "ACC-1",
            "transactionDirection": "SELL",
            "isin": _ISIN,
            "securityIdentifier": "SEC-1",
            "custodyCountry": "DE",
            "exchange": _EXCHANGE,
            "tradeCurrency": "EUR",
            "exanteRequestid": "req-rt",
            "buyingPower": "10000.00",
            "transactionNumber": "TXN-1",
            "numbers": 5.0,
            "realtimePrice": 135.5,
            "quotation": "UNIT",
        },
        "fees": [],
    }


# ---------------------------------------------------------------------------
# Basic calculate — sync (AC1-AC7)
# ---------------------------------------------------------------------------


class TestCalculateBasicSync:
    """AC1-AC7: basic-calculate facade, sync path."""

    @pytest.mark.parametrize("direction", [OrderDirection.BUY, OrderDirection.SELL])
    def test_market_dispatches_to_basic_path(self, direction: OrderDirection) -> None:
        raw = mock(httpx.Client)
        payload: dict[str, object] = {
            "direction": direction.value,
            "isin": _ISIN,
            "exchange": _EXCHANGE,
            "model": "MARKET",
            "units": _UNITS,
        }
        when(raw).request(
            "POST", _BASIC_PATH, headers=_default_headers(), json=payload, params=None
        ).thenReturn(_make_response(_calc_response_json()))

        result = _sync_resource(raw).calculate(
            _PORTFOLIO,
            OrderRequest(
                direction=direction,
                isin=_ISIN,
                exchange=_EXCHANGE,
                model=OrderModel.MARKET,
                units=_UNITS,
            ),
        )

        assert isinstance(result, CalculationResponse)
        verify(raw).request(
            "POST", _BASIC_PATH, headers=_default_headers(), json=payload, params=None
        )

    @pytest.mark.parametrize("direction", [OrderDirection.BUY, OrderDirection.SELL])
    def test_limit_dispatches_with_limit(self, direction: OrderDirection) -> None:
        raw = mock(httpx.Client)
        payload: dict[str, object] = {
            "direction": direction.value,
            "isin": _ISIN,
            "exchange": _EXCHANGE,
            "model": "LIMIT",
            "units": _UNITS,
            "limit": 135.0,
        }
        when(raw).request(
            "POST", _BASIC_PATH, headers=_default_headers(), json=payload, params=None
        ).thenReturn(_make_response(_calc_response_json()))

        result = _sync_resource(raw).calculate(
            _PORTFOLIO,
            OrderRequest(
                direction=direction,
                isin=_ISIN,
                exchange=_EXCHANGE,
                model=OrderModel.LIMIT,
                units=_UNITS,
                limit=135.0,
            ),
        )

        assert isinstance(result, CalculationResponse)
        verify(raw).request(
            "POST", _BASIC_PATH, headers=_default_headers(), json=payload, params=None
        )

    @pytest.mark.parametrize("direction", [OrderDirection.BUY, OrderDirection.SELL])
    def test_stop_limit_dispatches_with_stop_limit(
        self, direction: OrderDirection
    ) -> None:
        raw = mock(httpx.Client)
        payload: dict[str, object] = {
            "direction": direction.value,
            "isin": _ISIN,
            "exchange": _EXCHANGE,
            "model": "STOP_LIMIT",
            "units": _UNITS,
            "stopLimit": 120.0,
        }
        when(raw).request(
            "POST", _BASIC_PATH, headers=_default_headers(), json=payload, params=None
        ).thenReturn(_make_response(_calc_response_json()))

        result = _sync_resource(raw).calculate(
            _PORTFOLIO,
            OrderRequest(
                direction=direction,
                isin=_ISIN,
                exchange=_EXCHANGE,
                model=OrderModel.STOP_LIMIT,
                units=_UNITS,
                stop_limit=120.0,
            ),
        )

        assert isinstance(result, CalculationResponse)
        verify(raw).request(
            "POST", _BASIC_PATH, headers=_default_headers(), json=payload, params=None
        )

    def test_trailing_stop_loss_sell_dispatches_with_canonical_values(self) -> None:
        raw = mock(httpx.Client)
        payload: dict[str, object] = {
            "direction": "SELL",
            "isin": _ISIN,
            "exchange": _EXCHANGE,
            "model": "TRAILING_STOP_LOSS",
            "units": 2.0,
            "trailingStop": 10.0,
            "trailingStopType": "ABSOLUTE",
            "stopLimit": 15.0,
        }
        when(raw).request(
            "POST", _BASIC_PATH, headers=_default_headers(), json=payload, params=None
        ).thenReturn(_make_response(_calc_response_json()))

        result = _sync_resource(raw).calculate(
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
            ),
        )

        assert isinstance(result, CalculationResponse)
        verify(raw).request(
            "POST", _BASIC_PATH, headers=_default_headers(), json=payload, params=None
        )

    def test_oco_dispatches_with_limit_and_stop_limit(self) -> None:
        raw = mock(httpx.Client)
        payload: dict[str, object] = {
            "direction": "BUY",
            "isin": _ISIN,
            "exchange": _EXCHANGE,
            "model": "ONE_CANCELS_THE_OTHER",
            "units": _UNITS,
            "limit": 135.0,
            "stopLimit": 160.0,
        }
        when(raw).request(
            "POST", _BASIC_PATH, headers=_default_headers(), json=payload, params=None
        ).thenReturn(_make_response(_calc_response_json()))

        result = _sync_resource(raw).calculate(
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
        verify(raw).request(
            "POST", _BASIC_PATH, headers=_default_headers(), json=payload, params=None
        )

    def test_quote_dispatches(self) -> None:
        raw = mock(httpx.Client)
        payload: dict[str, object] = {
            "direction": "BUY",
            "isin": _ISIN,
            "exchange": _EXCHANGE,
            "model": "QUOTE",
            "units": _UNITS,
        }
        when(raw).request(
            "POST", _BASIC_PATH, headers=_default_headers(), json=payload, params=None
        ).thenReturn(_make_response(_calc_response_json()))

        result = _sync_resource(raw).calculate(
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
        verify(raw).request(
            "POST", _BASIC_PATH, headers=_default_headers(), json=payload, params=None
        )


# ---------------------------------------------------------------------------
# Basic calculate — async (AC11)
# ---------------------------------------------------------------------------


class TestCalculateBasicAsync:
    """AC11: async parity for basic-calculate cases."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("direction", [OrderDirection.BUY, OrderDirection.SELL])
    async def test_market_dispatches_async(self, direction: OrderDirection) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        payload: dict[str, object] = {
            "direction": direction.value,
            "isin": _ISIN,
            "exchange": _EXCHANGE,
            "model": "MARKET",
            "units": _UNITS,
        }
        when(raw).request(
            "POST", _BASIC_PATH, headers=_default_headers(), json=payload, params=None
        ).thenReturn(_make_response(_calc_response_json()))

        result = await _async_resource(raw).calculate(
            _PORTFOLIO,
            OrderRequest(
                direction=direction,
                isin=_ISIN,
                exchange=_EXCHANGE,
                model=OrderModel.MARKET,
                units=_UNITS,
            ),
        )

        assert isinstance(result, CalculationResponse)
        verify(raw).request(
            "POST", _BASIC_PATH, headers=_default_headers(), json=payload, params=None
        )

    @pytest.mark.asyncio
    @pytest.mark.parametrize("direction", [OrderDirection.BUY, OrderDirection.SELL])
    async def test_limit_dispatches_async(self, direction: OrderDirection) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        payload: dict[str, object] = {
            "direction": direction.value,
            "isin": _ISIN,
            "exchange": _EXCHANGE,
            "model": "LIMIT",
            "units": _UNITS,
            "limit": 135.0,
        }
        when(raw).request(
            "POST", _BASIC_PATH, headers=_default_headers(), json=payload, params=None
        ).thenReturn(_make_response(_calc_response_json()))

        result = await _async_resource(raw).calculate(
            _PORTFOLIO,
            OrderRequest(
                direction=direction,
                isin=_ISIN,
                exchange=_EXCHANGE,
                model=OrderModel.LIMIT,
                units=_UNITS,
                limit=135.0,
            ),
        )

        assert isinstance(result, CalculationResponse)
        verify(raw).request(
            "POST", _BASIC_PATH, headers=_default_headers(), json=payload, params=None
        )

    @pytest.mark.asyncio
    @pytest.mark.parametrize("direction", [OrderDirection.BUY, OrderDirection.SELL])
    async def test_stop_limit_dispatches_async(self, direction: OrderDirection) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        payload: dict[str, object] = {
            "direction": direction.value,
            "isin": _ISIN,
            "exchange": _EXCHANGE,
            "model": "STOP_LIMIT",
            "units": _UNITS,
            "stopLimit": 120.0,
        }
        when(raw).request(
            "POST", _BASIC_PATH, headers=_default_headers(), json=payload, params=None
        ).thenReturn(_make_response(_calc_response_json()))

        result = await _async_resource(raw).calculate(
            _PORTFOLIO,
            OrderRequest(
                direction=direction,
                isin=_ISIN,
                exchange=_EXCHANGE,
                model=OrderModel.STOP_LIMIT,
                units=_UNITS,
                stop_limit=120.0,
            ),
        )

        assert isinstance(result, CalculationResponse)
        verify(raw).request(
            "POST", _BASIC_PATH, headers=_default_headers(), json=payload, params=None
        )

    @pytest.mark.asyncio
    async def test_trailing_stop_loss_sell_dispatches_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        payload: dict[str, object] = {
            "direction": "SELL",
            "isin": _ISIN,
            "exchange": _EXCHANGE,
            "model": "TRAILING_STOP_LOSS",
            "units": 2.0,
            "trailingStop": 10.0,
            "trailingStopType": "ABSOLUTE",
            "stopLimit": 15.0,
        }
        when(raw).request(
            "POST", _BASIC_PATH, headers=_default_headers(), json=payload, params=None
        ).thenReturn(_make_response(_calc_response_json()))

        result = await _async_resource(raw).calculate(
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
            ),
        )

        assert isinstance(result, CalculationResponse)
        verify(raw).request(
            "POST", _BASIC_PATH, headers=_default_headers(), json=payload, params=None
        )

    @pytest.mark.asyncio
    async def test_oco_dispatches_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        payload: dict[str, object] = {
            "direction": "BUY",
            "isin": _ISIN,
            "exchange": _EXCHANGE,
            "model": "ONE_CANCELS_THE_OTHER",
            "units": _UNITS,
            "limit": 135.0,
            "stopLimit": 160.0,
        }
        when(raw).request(
            "POST", _BASIC_PATH, headers=_default_headers(), json=payload, params=None
        ).thenReturn(_make_response(_calc_response_json()))

        result = await _async_resource(raw).calculate(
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
        verify(raw).request(
            "POST", _BASIC_PATH, headers=_default_headers(), json=payload, params=None
        )

    @pytest.mark.asyncio
    async def test_quote_dispatches_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        payload: dict[str, object] = {
            "direction": "BUY",
            "isin": _ISIN,
            "exchange": _EXCHANGE,
            "model": "QUOTE",
            "units": _UNITS,
        }
        when(raw).request(
            "POST", _BASIC_PATH, headers=_default_headers(), json=payload, params=None
        ).thenReturn(_make_response(_calc_response_json()))

        result = await _async_resource(raw).calculate(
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
        verify(raw).request(
            "POST", _BASIC_PATH, headers=_default_headers(), json=payload, params=None
        )


# ---------------------------------------------------------------------------
# Realtime calculate — sync (AC9)
# ---------------------------------------------------------------------------


class TestCalculateRealtimeSync:
    """AC9: realtime-calculate facade, sync path."""

    def test_buy_dispatches(self) -> None:
        raw = mock(httpx.Client)
        payload: dict[str, object] = {
            "direction": "BUY",
            "isin": _ISIN,
            "exchange": _REALTIME_EXCHANGE,
            "units": 5.0,
        }
        when(raw).request(
            "POST",
            _REALTIME_PATH,
            headers=_default_headers(),
            json=payload,
            params=None,
        ).thenReturn(_make_response(_realtime_calc_response_json()))

        result = _sync_resource(raw).calculate_realtime(
            _PORTFOLIO,
            RealtimeOrderRequest(
                direction=OrderDirection.BUY,
                isin=_ISIN,
                exchange=_REALTIME_EXCHANGE,
                units=5.0,
            ),
        )

        assert isinstance(result, CalculationRealtimeResponse)
        verify(raw).request(
            "POST",
            _REALTIME_PATH,
            headers=_default_headers(),
            json=payload,
            params=None,
        )

    def test_sell_with_custody_country_dispatches(self) -> None:
        raw = mock(httpx.Client)
        payload: dict[str, object] = {
            "direction": "SELL",
            "isin": _REALTIME_SELL_ISIN,
            "exchange": _REALTIME_EXCHANGE,
            "units": 5.0,
            "custodyCountry": "DE",
        }
        when(raw).request(
            "POST",
            _REALTIME_PATH,
            headers=_default_headers(),
            json=payload,
            params=None,
        ).thenReturn(_make_response(_realtime_calc_response_json()))

        result = _sync_resource(raw).calculate_realtime(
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
        verify(raw).request(
            "POST",
            _REALTIME_PATH,
            headers=_default_headers(),
            json=payload,
            params=None,
        )

    def test_sell_without_custody_country_dispatches(self) -> None:
        raw = mock(httpx.Client)
        payload: dict[str, object] = {
            "direction": "SELL",
            "isin": _REALTIME_SELL_ISIN,
            "exchange": _REALTIME_EXCHANGE,
            "units": 5.0,
        }
        when(raw).request(
            "POST",
            _REALTIME_PATH,
            headers=_default_headers(),
            json=payload,
            params=None,
        ).thenReturn(_make_response(_realtime_calc_response_json()))

        result = _sync_resource(raw).calculate_realtime(
            _PORTFOLIO,
            RealtimeOrderRequest(
                direction=OrderDirection.SELL,
                isin=_REALTIME_SELL_ISIN,
                exchange=_REALTIME_EXCHANGE,
                units=5.0,
            ),
        )

        assert isinstance(result, CalculationRealtimeResponse)
        verify(raw).request(
            "POST",
            _REALTIME_PATH,
            headers=_default_headers(),
            json=payload,
            params=None,
        )


# ---------------------------------------------------------------------------
# Realtime calculate — async (AC12)
# ---------------------------------------------------------------------------


class TestCalculateRealtimeAsync:
    """AC12: async parity for realtime-calculate cases."""

    @pytest.mark.asyncio
    async def test_buy_dispatches_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        payload: dict[str, object] = {
            "direction": "BUY",
            "isin": _ISIN,
            "exchange": _REALTIME_EXCHANGE,
            "units": 5.0,
        }
        when(raw).request(
            "POST",
            _REALTIME_PATH,
            headers=_default_headers(),
            json=payload,
            params=None,
        ).thenReturn(_make_response(_realtime_calc_response_json()))

        result = await _async_resource(raw).calculate_realtime(
            _PORTFOLIO,
            RealtimeOrderRequest(
                direction=OrderDirection.BUY,
                isin=_ISIN,
                exchange=_REALTIME_EXCHANGE,
                units=5.0,
            ),
        )

        assert isinstance(result, CalculationRealtimeResponse)
        verify(raw).request(
            "POST",
            _REALTIME_PATH,
            headers=_default_headers(),
            json=payload,
            params=None,
        )

    @pytest.mark.asyncio
    async def test_sell_with_custody_country_dispatches_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        payload: dict[str, object] = {
            "direction": "SELL",
            "isin": _REALTIME_SELL_ISIN,
            "exchange": _REALTIME_EXCHANGE,
            "units": 5.0,
            "custodyCountry": "DE",
        }
        when(raw).request(
            "POST",
            _REALTIME_PATH,
            headers=_default_headers(),
            json=payload,
            params=None,
        ).thenReturn(_make_response(_realtime_calc_response_json()))

        result = await _async_resource(raw).calculate_realtime(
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
        verify(raw).request(
            "POST",
            _REALTIME_PATH,
            headers=_default_headers(),
            json=payload,
            params=None,
        )

    @pytest.mark.asyncio
    async def test_sell_without_custody_country_dispatches_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        payload: dict[str, object] = {
            "direction": "SELL",
            "isin": _REALTIME_SELL_ISIN,
            "exchange": _REALTIME_EXCHANGE,
            "units": 5.0,
        }
        when(raw).request(
            "POST",
            _REALTIME_PATH,
            headers=_default_headers(),
            json=payload,
            params=None,
        ).thenReturn(_make_response(_realtime_calc_response_json()))

        result = await _async_resource(raw).calculate_realtime(
            _PORTFOLIO,
            RealtimeOrderRequest(
                direction=OrderDirection.SELL,
                isin=_REALTIME_SELL_ISIN,
                exchange=_REALTIME_EXCHANGE,
                units=5.0,
            ),
        )

        assert isinstance(result, CalculationRealtimeResponse)
        verify(raw).request(
            "POST",
            _REALTIME_PATH,
            headers=_default_headers(),
            json=payload,
            params=None,
        )


# ---------------------------------------------------------------------------
# Request validation — per-model (AC8)
# ---------------------------------------------------------------------------


class TestCalculateRequestValidation:
    """AC8: per-model validation at the OrderRequest layer."""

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
# Error mapping (AC13-AC16)
# ---------------------------------------------------------------------------


class TestCalculateErrorMapping:
    """AC13-AC16: 4xx messageKey codes mapped to the correct SDK exception."""

    def test_falselimitstep_raises_invalid_limit_step_error(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(...).thenReturn(_make_error_response(422, "FALSELIMITSTEP"))

        with pytest.raises(InvalidLimitStepError):
            _sync_resource(raw).calculate(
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
        raw = mock(httpx.Client)
        when(raw).request(...).thenReturn(_make_error_response(422, "STOPLIMIT_LOW"))

        with pytest.raises(StopLimitTooLowError):
            _sync_resource(raw).calculate(
                _PORTFOLIO,
                OrderRequest(
                    direction=OrderDirection.SELL,
                    isin=_ISIN,
                    exchange=_EXCHANGE,
                    model=OrderModel.STOP_LIMIT,
                    units=_UNITS,
                    stop_limit=5.0,
                ),
            )

    def test_pennystocks_mandatorylimit_raises_penny_stock_limit_required_error(
        self,
    ) -> None:
        raw = mock(httpx.Client)
        when(raw).request(...).thenReturn(
            _make_error_response(400, "PENNYSTOCKS_MANDATORYLIMIT")
        )

        with pytest.raises(PennyStockLimitRequiredError):
            _sync_resource(raw).calculate(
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
        raw = mock(httpx.Client)
        when(raw).request(...).thenReturn(_make_error_response(404, "ASSET_NOT_FOUND"))

        with pytest.raises(NotFoundError):
            _sync_resource(raw).calculate(
                _PORTFOLIO,
                OrderRequest(
                    direction=OrderDirection.BUY,
                    isin=_ISIN,
                    exchange=_EXCHANGE,
                    model=OrderModel.MARKET,
                    units=_UNITS,
                ),
            )
