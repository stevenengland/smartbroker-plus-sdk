"""Tests for the OrderModifications resource."""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

import inspect
from typing import cast

import httpx
import pytest
from mockito import mock, when

from smartbroker_plus_api._transport._two_factor_guard import (
    AsyncTwoFactorGuardedHttpTransport,
    TwoFactorGuardedHttpTransport,
)
from smartbroker_plus_api import (
    CalculatedModificationValues,
    CalculatedModificationValuesResponse,
    ModificationCalculationRequest,
    ModificationHistory,
    ModificationProperties,
    ModificationRequest,
    ModificationRequestStatus,
    ModificationValues,
)
from smartbroker_plus_api import Order, OrderModel
from smartbroker_plus_api._resources._order_modifications import (
    AsyncOrderModifications,
    OrderModifications,
)
from smartbroker_plus_api._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)
from smartbroker_plus_api._transport._auth_policy import (
    ApiKeyBearerPolicy,
    AsyncApiKeyBearerPolicy,
)
from tests.transport.conftest import async_future

_API_KEY = "key"
_BEARER = "tok"
_PORTFOLIO = "P-1"
_ORDER_NUMBER = "ORD-001"

_MOD_PROPS_PATH = (
    f"/v1/portfolios/{_PORTFOLIO}/orders/{_ORDER_NUMBER}/modification-properties"
)
_CALC_MOD_PATH = (
    f"/v1/portfolios/{_PORTFOLIO}/orders/{_ORDER_NUMBER}/calculate-modification"
)
_MODIFY_PATH = f"/v1/portfolios/{_PORTFOLIO}/orders/{_ORDER_NUMBER}/modify"
_MOD_HISTORY_PATH = (
    f"/v1/portfolios/{_PORTFOLIO}/orders/{_ORDER_NUMBER}/modification-history"
)


# ---------------------------------------------------------------------------
# JSON builders
# ---------------------------------------------------------------------------


def _order_json() -> dict[str, object]:
    return {
        "id": 1234567,
        "number": _ORDER_NUMBER,
        "isin": "DE000A0F5UF5",
        "assetName": "Test AG",
        "assetQuotation": "UNIT",
        "instrumentType": "SHARE",
        "direction": "BUY",
        "exchange": "NAD",
        "units": 10.0,
        "model": "LIMIT",
        "status": "OPEN",
        "validityType": "GOOD_FOR_THE_DAY",
        "isCancellable": True,
        "isModifiable": True,
        "creationDateTime": "2024-01-15T10:00:00Z",
        "tradeCurrency": "EUR",
        "limit": 42.5,
    }


def _modification_properties_json() -> dict[str, object]:
    return {
        "orderData": _order_json(),
        "currentValues": {
            "model": "LIMIT",
            "limit": 42.5,
            "validityType": "GOOD_FOR_THE_DAY",
        },
        "capabilities": {
            "canChangeModel": True,
            "canChangeLimit": True,
            "canChangeStopLimit": False,
            "canChangeTrailingStop": False,
            "canChangeValidityDateTime": True,
            "allowedOrderModels": ["LIMIT"],
            "allowedValidityTypes": ["GOOD_FOR_THE_DAY", "GOOD_TILL_CANCELLED"],
            "allowedTrailingStopTypes": [],
        },
    }


def _calculated_modification_response_json() -> dict[str, object]:
    return {
        "modificationValues": {
            "model": "LIMIT",
            "limit": 45.0,
            "validityType": "GOOD_FOR_THE_DAY",
            "exanteRequestid": "req-mod-123",
        }
    }


def _modification_history_json() -> dict[str, object]:
    return {
        "orderData": _order_json(),
        "modificationHistory": [
            {
                "id": 99,
                "requestNumber": "REQ-001",
                "createdOn": "2024-01-15T10:30:00Z",
                "modifiedOn": "2024-01-15T10:31:00Z",
                "status": "PROCESSED",
                "model": "LIMIT",
                "limit": 45.0,
                "validityType": "GOOD_FOR_THE_DAY",
            }
        ],
    }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_response(json_body: object) -> httpx.Response:
    return httpx.Response(
        200,
        json=json_body,
        request=httpx.Request("GET", "http://test/"),
    )


def _default_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {_BEARER}", "X-API-KEY": _API_KEY}


def _sync_resource(
    raw: httpx.Client,
    guard: TwoFactorGuardedHttpTransport | None = None,
) -> OrderModifications:
    if guard is None:
        guard = cast(TwoFactorGuardedHttpTransport, mock(TwoFactorGuardedHttpTransport))
        when(guard).request(...).thenReturn(None)
    return OrderModifications(
        HttpTransport(client=raw, auth=ApiKeyBearerPolicy(_API_KEY, _BEARER)),
        http_guard=guard,
    )


def _async_resource(
    raw: httpx.AsyncClient,
    guard: AsyncTwoFactorGuardedHttpTransport | None = None,
) -> AsyncOrderModifications:
    if guard is None:
        guard = cast(
            AsyncTwoFactorGuardedHttpTransport,
            mock(AsyncTwoFactorGuardedHttpTransport),
        )
        when(guard).request(...).thenReturn(async_future(None))
    return AsyncOrderModifications(
        AsyncHttpTransport(client=raw, auth=AsyncApiKeyBearerPolicy(_API_KEY, _BEARER)),
        http_guard=guard,
    )


# ---------------------------------------------------------------------------
# get_modification_properties (sync)
# ---------------------------------------------------------------------------


class TestGetModificationProperties:
    def test_returns_modification_properties(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        response = _make_response(_modification_properties_json())
        when(raw).request(
            "GET",
            _MOD_PROPS_PATH,
            headers=_default_headers(),
            json=None,
            params=None,
        ).thenReturn(response)

        result = _sync_resource(raw).get_modification_properties(
            _PORTFOLIO, _ORDER_NUMBER
        )

        assert isinstance(result, ModificationProperties)
        assert isinstance(result.order_data, Order)
        assert result.capabilities.can_change_model is True

    def test_raises_value_error_on_invalid_portfolio_id(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        with pytest.raises(ValueError):
            _sync_resource(raw).get_modification_properties("P/1", _ORDER_NUMBER)

    def test_raises_value_error_on_invalid_order_number(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        with pytest.raises(ValueError):
            _sync_resource(raw).get_modification_properties(_PORTFOLIO, "ORD/001")


# ---------------------------------------------------------------------------
# calculate_modification (sync)
# ---------------------------------------------------------------------------


class TestCalculateModification:
    def test_returns_calculated_values(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        response = _make_response(_calculated_modification_response_json())
        order = Order.model_validate(_order_json())
        request = ModificationCalculationRequest(order_data=order, limit=45.0)
        when(raw).request(
            "POST",
            _CALC_MOD_PATH,
            headers=_default_headers(),
            json=request.model_dump(by_alias=True, exclude_none=True),
            params=None,
        ).thenReturn(response)

        result = _sync_resource(raw).calculate_modification(
            _PORTFOLIO, _ORDER_NUMBER, request
        )

        assert isinstance(result, CalculatedModificationValuesResponse)
        assert result.modification_values.exante_request_id == "req-mod-123"

    def test_raises_value_error_on_invalid_portfolio_id(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        order = Order.model_validate(_order_json())
        request = ModificationCalculationRequest(order_data=order)
        with pytest.raises(ValueError):
            _sync_resource(raw).calculate_modification("P/1", _ORDER_NUMBER, request)

    def test_raises_value_error_on_invalid_order_number(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        order = Order.model_validate(_order_json())
        request = ModificationCalculationRequest(order_data=order)
        with pytest.raises(ValueError):
            _sync_resource(raw).calculate_modification(_PORTFOLIO, "ORD/001", request)


# ---------------------------------------------------------------------------
# modify_order (sync)
# ---------------------------------------------------------------------------


def _make_modification_request(
    order: Order,
    exante_request_id: str = "req-mod-123",
) -> ModificationRequest:
    calculated = CalculatedModificationValues.model_validate(
        {"model": "LIMIT", "limit": 45.0, "exanteRequestid": exante_request_id}
    )
    modification_values = ModificationValues(model=OrderModel.LIMIT, limit=45.0)
    return ModificationRequest(
        order_data=order,
        calculated=calculated,
        modification_values=modification_values,
    )


class TestModifyOrder:
    def test_modifies_order_via_guard(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        guard = mock(TwoFactorGuardedHttpTransport)
        order = Order.model_validate(_order_json())
        request = _make_modification_request(order)
        when(guard).request(...).thenReturn(Order.model_validate(_order_json()))

        result = _sync_resource(raw, guard).modify_order(
            _PORTFOLIO, _ORDER_NUMBER, request
        )

        assert isinstance(result, Order)
        assert result.number == _ORDER_NUMBER

    def test_raises_value_error_on_missing_exante_request_id(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        order = Order.model_validate(_order_json())
        calculated_no_id = CalculatedModificationValues.model_validate({})
        request = ModificationRequest(
            order_data=order,
            calculated=calculated_no_id,
            modification_values=ModificationValues(model=OrderModel.LIMIT),
        )
        with pytest.raises(ValueError):
            _sync_resource(raw).modify_order(_PORTFOLIO, _ORDER_NUMBER, request)

    def test_raises_value_error_on_invalid_portfolio_id(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        order = Order.model_validate(_order_json())
        request = _make_modification_request(order)
        with pytest.raises(ValueError):
            _sync_resource(raw).modify_order("P/1", _ORDER_NUMBER, request)

    def test_raises_value_error_on_invalid_order_number(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        order = Order.model_validate(_order_json())
        request = _make_modification_request(order)
        with pytest.raises(ValueError):
            _sync_resource(raw).modify_order(_PORTFOLIO, "ORD/001", request)


# ---------------------------------------------------------------------------
# get_modification_history (sync)
# ---------------------------------------------------------------------------


class TestGetModificationHistory:
    def test_returns_modification_history(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        response = _make_response(_modification_history_json())
        when(raw).request(
            "GET",
            _MOD_HISTORY_PATH,
            headers=_default_headers(),
            json=None,
            params=None,
        ).thenReturn(response)

        result = _sync_resource(raw).get_modification_history(_PORTFOLIO, _ORDER_NUMBER)

        assert isinstance(result, ModificationHistory)
        assert len(result.modification_history) == 1
        assert (
            result.modification_history[0].status == ModificationRequestStatus.PROCESSED
        )

    def test_raises_value_error_on_invalid_portfolio_id(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        with pytest.raises(ValueError):
            _sync_resource(raw).get_modification_history("P/1", _ORDER_NUMBER)

    def test_raises_value_error_on_invalid_order_number(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        with pytest.raises(ValueError):
            _sync_resource(raw).get_modification_history(_PORTFOLIO, "ORD/001")


# ---------------------------------------------------------------------------
# Async mirrors
# ---------------------------------------------------------------------------


class TestAsyncOrderModificationsInterface:
    """Async methods have correct signatures (async def)."""

    def test_get_modification_properties_is_coroutine(self) -> None:
        assert inspect.iscoroutinefunction(
            AsyncOrderModifications.get_modification_properties
        )

    def test_calculate_modification_is_coroutine(self) -> None:
        assert inspect.iscoroutinefunction(
            AsyncOrderModifications.calculate_modification
        )

    def test_modify_order_is_coroutine(self) -> None:
        assert inspect.iscoroutinefunction(AsyncOrderModifications.modify_order)

    def test_get_modification_history_is_coroutine(self) -> None:
        assert inspect.iscoroutinefunction(
            AsyncOrderModifications.get_modification_history
        )


class TestAsyncGetModificationProperties:
    @pytest.mark.asyncio
    async def test_returns_modification_properties(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        response = _make_response(_modification_properties_json())
        when(raw).request(
            "GET",
            _MOD_PROPS_PATH,
            headers=_default_headers(),
            json=None,
            params=None,
        ).thenReturn(async_future(response))

        result = await _async_resource(raw).get_modification_properties(
            _PORTFOLIO, _ORDER_NUMBER
        )

        assert isinstance(result, ModificationProperties)
        assert result.capabilities.can_change_model is True

    @pytest.mark.asyncio
    async def test_raises_value_error_on_invalid_portfolio_id(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        with pytest.raises(ValueError):
            await _async_resource(raw).get_modification_properties("P/1", _ORDER_NUMBER)

    @pytest.mark.asyncio
    async def test_raises_value_error_on_invalid_order_number(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        with pytest.raises(ValueError):
            await _async_resource(raw).get_modification_properties(
                _PORTFOLIO, "ORD/001"
            )


class TestAsyncCalculateModification:
    @pytest.mark.asyncio
    async def test_returns_calculated_values(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        response = _make_response(_calculated_modification_response_json())
        order = Order.model_validate(_order_json())
        request = ModificationCalculationRequest(order_data=order, limit=45.0)
        when(raw).request(
            "POST",
            _CALC_MOD_PATH,
            headers=_default_headers(),
            json=request.model_dump(by_alias=True, exclude_none=True),
            params=None,
        ).thenReturn(async_future(response))

        result = await _async_resource(raw).calculate_modification(
            _PORTFOLIO, _ORDER_NUMBER, request
        )

        assert isinstance(result, CalculatedModificationValuesResponse)
        assert result.modification_values.exante_request_id == "req-mod-123"

    @pytest.mark.asyncio
    async def test_raises_value_error_on_invalid_portfolio_id(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        order = Order.model_validate(_order_json())
        request = ModificationCalculationRequest(order_data=order)
        with pytest.raises(ValueError):
            await _async_resource(raw).calculate_modification(
                "P/1", _ORDER_NUMBER, request
            )

    @pytest.mark.asyncio
    async def test_raises_value_error_on_invalid_order_number(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        order = Order.model_validate(_order_json())
        request = ModificationCalculationRequest(order_data=order)
        with pytest.raises(ValueError):
            await _async_resource(raw).calculate_modification(
                _PORTFOLIO, "ORD/001", request
            )


class TestAsyncModifyOrder:
    @pytest.mark.asyncio
    async def test_modifies_order_via_guard(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        guard = mock(AsyncTwoFactorGuardedHttpTransport)
        order = Order.model_validate(_order_json())
        request = _make_modification_request(order)
        when(guard).request(...).thenReturn(
            async_future(Order.model_validate(_order_json()))
        )

        result = await _async_resource(raw, guard).modify_order(
            _PORTFOLIO, _ORDER_NUMBER, request
        )

        assert isinstance(result, Order)
        assert result.number == _ORDER_NUMBER

    @pytest.mark.asyncio
    async def test_raises_value_error_on_missing_exante_request_id(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        order = Order.model_validate(_order_json())
        calculated_no_id = CalculatedModificationValues.model_validate({})
        request = ModificationRequest(
            order_data=order,
            calculated=calculated_no_id,
            modification_values=ModificationValues(model=OrderModel.LIMIT),
        )
        with pytest.raises(ValueError):
            await _async_resource(raw).modify_order(_PORTFOLIO, _ORDER_NUMBER, request)

    @pytest.mark.asyncio
    async def test_raises_value_error_on_invalid_portfolio_id(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        order = Order.model_validate(_order_json())
        request = _make_modification_request(order)
        with pytest.raises(ValueError):
            await _async_resource(raw).modify_order("P/1", _ORDER_NUMBER, request)

    @pytest.mark.asyncio
    async def test_raises_value_error_on_invalid_order_number(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        order = Order.model_validate(_order_json())
        request = _make_modification_request(order)
        with pytest.raises(ValueError):
            await _async_resource(raw).modify_order(_PORTFOLIO, "ORD/001", request)


class TestAsyncGetModificationHistory:
    @pytest.mark.asyncio
    async def test_returns_modification_history(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        response = _make_response(_modification_history_json())
        when(raw).request(
            "GET",
            _MOD_HISTORY_PATH,
            headers=_default_headers(),
            json=None,
            params=None,
        ).thenReturn(async_future(response))

        result = await _async_resource(raw).get_modification_history(
            _PORTFOLIO, _ORDER_NUMBER
        )

        assert isinstance(result, ModificationHistory)
        assert len(result.modification_history) == 1

    @pytest.mark.asyncio
    async def test_raises_value_error_on_invalid_portfolio_id(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        with pytest.raises(ValueError):
            await _async_resource(raw).get_modification_history("P/1", _ORDER_NUMBER)

    @pytest.mark.asyncio
    async def test_raises_value_error_on_invalid_order_number(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        with pytest.raises(ValueError):
            await _async_resource(raw).get_modification_history(_PORTFOLIO, "ORD/001")
