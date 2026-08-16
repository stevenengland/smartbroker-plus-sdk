"""Tests for the Orders.get_by_internal_id facade.

Exercises internal resource layer; retains internal imports per public-surface
exception rule (see issue #45).
"""

from typing import cast

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_sdk import Order
from smartbroker_plus_sdk._resources._orders import Orders as OrdersResource
from smartbroker_plus_sdk._resources._orders_async import AsyncOrders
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
from tests._order_fixtures import (  # private-import-allow: test-suite-internal helper
    depot_booking_json,
)
from tests.resources._stub_credentials import (  # private-import-allow: test-suite-internal helper
    API_KEY,
    BEARER,
    default_headers,
)

_PORTFOLIO = "P-1"
_INTERNAL_ID = 12345
_BY_INTERNAL_ID_PATH = f"/b2b/api/v1/portfolios/{_PORTFOLIO}/orders/byid/{_INTERNAL_ID}"


def _order_response_json() -> dict[str, object]:
    return {
        "id": _INTERNAL_ID,
        "number": "ORD-001",
        "isin": "US67066G1040",
        "assetName": "NVIDIA Corp",
        "assetQuotation": "UNIT",
        "instrumentType": "SHARE",
        "direction": "BUY",
        "exchange": "NAD",
        "units": 10.0,
        "model": "MARKET",
        "status": "OPEN",
        "validityType": "GOOD_FOR_THE_DAY",
        "isCancellable": True,
        "isModifiable": True,
        "creationDateTime": "2026-04-04T10:00:00Z",
        "tradeCurrency": "EUR",
    }


def _make_response(json_body: object) -> httpx.Response:
    return httpx.Response(
        200,
        json=json_body,
        request=httpx.Request("GET", "http://test/"),
    )


def _sync_resource(raw: httpx.Client) -> OrdersResource:
    return OrdersResource(
        HttpTransport(client=raw, auth=ApiKeyBearerPolicy(API_KEY, BEARER)),
        http_guard=mock(TwoFactorGuardedHttpTransport),
    )


def _async_resource(raw: httpx.AsyncClient) -> AsyncOrders:
    return AsyncOrders(
        AsyncHttpTransport(client=raw, auth=AsyncApiKeyBearerPolicy(API_KEY, BEARER)),
        http_guard=mock(AsyncTwoFactorGuardedHttpTransport),
    )


class TestOrdersGetByInternalIdFacade:
    """Orders.get_by_internal_id returns a bare Order, not the list wrapper."""

    def test_get_by_internal_id_returns_a_single_order(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "GET",
            _BY_INTERNAL_ID_PATH,
            headers=default_headers(),
            json=None,
            params=None,
        ).thenReturn(_make_response(_order_response_json()))

        result = _sync_resource(raw).get_by_internal_id(_PORTFOLIO, _INTERNAL_ID)

        assert isinstance(result, Order)
        assert result.id == _INTERNAL_ID
        verify(raw, times=1).request(
            "GET",
            _BY_INTERNAL_ID_PATH,
            headers=default_headers(),
            json=None,
            params=None,
        )

    @pytest.mark.asyncio
    async def test_get_by_internal_id_async_returns_a_single_order(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(
            "GET",
            _BY_INTERNAL_ID_PATH,
            headers=default_headers(),
            json=None,
            params=None,
        ).thenReturn(_make_response(_order_response_json()))

        result = await _async_resource(raw).get_by_internal_id(_PORTFOLIO, _INTERNAL_ID)

        assert isinstance(result, Order)
        assert result.id == _INTERNAL_ID
        verify(raw, times=1).request(
            "GET",
            _BY_INTERNAL_ID_PATH,
            headers=default_headers(),
            json=None,
            params=None,
        )

    def test_an_unsafe_portfolio_id_is_rejected_before_any_request(self) -> None:
        raw = mock(httpx.Client)

        with pytest.raises(ValueError, match="invalid characters"):
            _sync_resource(raw).get_by_internal_id("../evil", _INTERNAL_ID)

    def test_an_empty_portfolio_id_is_rejected_before_any_request(self) -> None:
        raw = mock(httpx.Client)

        with pytest.raises(ValueError, match="invalid characters"):
            _sync_resource(raw).get_by_internal_id("", _INTERNAL_ID)


class TestOrdersGetByInternalIdOnADepotBooking:
    """A depot booking is retrievable by its internal id like any order."""

    def test_get_by_internal_id_returns_the_booking(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "GET",
            _BY_INTERNAL_ID_PATH,
            headers=default_headers(),
            json=None,
            params=None,
        ).thenReturn(_make_response(depot_booking_json(id=_INTERNAL_ID)))

        result = _sync_resource(raw).get_by_internal_id(_PORTFOLIO, _INTERNAL_ID)

        assert result.number == "BOOK-001"
        assert result.exchange is None

    @pytest.mark.asyncio
    async def test_get_by_internal_id_returns_the_booking_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(
            "GET",
            _BY_INTERNAL_ID_PATH,
            headers=default_headers(),
            json=None,
            params=None,
        ).thenReturn(_make_response(depot_booking_json(id=_INTERNAL_ID)))

        result = await _async_resource(raw).get_by_internal_id(_PORTFOLIO, _INTERNAL_ID)

        assert result.number == "BOOK-001"
        assert result.exchange is None
