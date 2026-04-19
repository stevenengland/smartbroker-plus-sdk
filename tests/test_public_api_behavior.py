"""Smoke tests driving SmartbrokerClient/AsyncSmartbrokerClient from the public surface."""

from typing import cast

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_api import (
    AsyncSmartbrokerClient,
    OrderDirectionFilter,
    OrderListFilters,
    SmartbrokerClient,
)
from tests.transport.conftest import async_future

_BASE_URL = "https://api.example.com"
_TOKEN_URL = "https://auth.example.com/realms/test/protocol/openid-connect/token"
_API_KEY = "key"
_CLIENT_ID = "cid"
_CLIENT_SECRET = "secret"
_PORTFOLIO = "P-1"
_ORDER = "ORD-001"
_ACCOUNT = "ACC-001"
_ISIN = "US67066G1040"
_EXANTE = "exante-abc-123"


def _token_json() -> dict[str, object]:
    return {
        "access_token": "tok",
        "refresh_token": "ref",
        "expires_in": 300,
        "token_type": "Bearer",
    }


def _api_resp(body: object) -> httpx.Response:
    return httpx.Response(200, json=body, request=httpx.Request("GET", _BASE_URL))


def _order_json() -> dict[str, object]:
    return {
        "id": 1,
        "number": _ORDER,
        "isin": _ISIN,
        "assetName": "Test AG",
        "assetQuotation": "UNIT",
        "instrumentType": "SHARE",
        "direction": "BUY",
        "exchange": "NAD",
        "units": 1.0,
        "model": "MARKET",
        "status": "OPEN",
        "validityType": "GOOD_FOR_THE_DAY",
        "isCancellable": True,
        "isModifiable": True,
        "creationDateTime": "2024-01-15T10:00:00Z",
        "tradeCurrency": "EUR",
    }


def _orders_json() -> dict[str, object]:
    return {"items": [], "size": 0, "total": 0}


def _positions_json() -> dict[str, object]:
    return {"items": [], "size": 0, "total": 0}


def _profile_json() -> dict[str, object]:
    return {
        "accountNumber": "ACC-001",
        "custodyAccountNumber": "CUS-001",
        "customerNumber": "CN-001",
    }


def _account_txns_json() -> dict[str, object]:
    return {"accountTransactionList": []}


def _mod_props_json() -> dict[str, object]:
    return {"orderData": _order_json(), "currentValues": {}, "capabilities": {}}


def _filters() -> OrderListFilters:
    return OrderListFilters(order_direction=OrderDirectionFilter.ALL)


def _make_sync(raw: httpx.Client, body: object) -> SmartbrokerClient:
    when(raw).post(...).thenReturn(httpx.Response(200, json=_token_json()))
    when(raw).request(...).thenReturn(_api_resp(body))
    client = SmartbrokerClient(
        base_url=_BASE_URL,
        token_url=_TOKEN_URL,
        api_key=_API_KEY,
        client_id=_CLIENT_ID,
        client_secret=_CLIENT_SECRET,
        httpx_client=raw,
    )
    client.exchange_authorization_code("code", "https://r.co", "v")
    return client


async def _make_async(raw: httpx.AsyncClient, body: object) -> AsyncSmartbrokerClient:
    when(raw).post(...).thenReturn(
        async_future(httpx.Response(200, json=_token_json()))
    )
    when(raw).request(...).thenReturn(async_future(_api_resp(body)))
    client = AsyncSmartbrokerClient(
        base_url=_BASE_URL,
        token_url=_TOKEN_URL,
        api_key=_API_KEY,
        client_id=_CLIENT_ID,
        client_secret=_CLIENT_SECRET,
        httpx_client=raw,
    )
    await client.exchange_authorization_code("code", "https://r.co", "v")
    return client


class TestOrdersSmoke:
    """Smoke tests for the orders resource."""

    def test_sync_get_open_orders_calls_http(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        client = _make_sync(raw, _orders_json())
        client.orders.get_open_orders(_PORTFOLIO, _filters())
        verify(raw).request(...)

    @pytest.mark.asyncio
    async def test_async_get_open_orders_calls_http(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        client = await _make_async(raw, _orders_json())
        await client.orders.get_open_orders(_PORTFOLIO, _filters())
        verify(raw).request(...)


class TestPortfoliosSmoke:
    """Smoke tests for the portfolios resource."""

    def test_sync_get_portfolios_calls_http(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        client = _make_sync(raw, [])
        client.portfolios.get_portfolios()
        verify(raw).request(...)

    @pytest.mark.asyncio
    async def test_async_get_portfolios_calls_http(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        client = await _make_async(raw, [])
        await client.portfolios.get_portfolios()
        verify(raw).request(...)


class TestPositionsSmoke:
    """Smoke tests for the positions resource."""

    def test_sync_get_positions_calls_http(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        client = _make_sync(raw, _positions_json())
        client.positions.get_positions(_PORTFOLIO)
        verify(raw).request(...)

    @pytest.mark.asyncio
    async def test_async_get_positions_calls_http(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        client = await _make_async(raw, _positions_json())
        await client.positions.get_positions(_PORTFOLIO)
        verify(raw).request(...)


class TestTradeabilitySmoke:
    """Smoke tests for the tradeability resource."""

    def test_sync_check_tradeability_calls_http(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        client = _make_sync(raw, {})
        client.tradeability.check_tradeability(_PORTFOLIO, _ISIN)
        verify(raw).request(...)

    @pytest.mark.asyncio
    async def test_async_check_tradeability_calls_http(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        client = await _make_async(raw, {})
        await client.tradeability.check_tradeability(_PORTFOLIO, _ISIN)
        verify(raw).request(...)


class TestMarketstateSmoke:
    """Smoke tests for the marketstate resource."""

    def test_sync_get_crypto_prices_calls_http(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        client = _make_sync(raw, {})
        client.marketstate.get_crypto_prices(_ISIN)
        verify(raw).request(...)

    @pytest.mark.asyncio
    async def test_async_get_crypto_prices_calls_http(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        client = await _make_async(raw, {})
        await client.marketstate.get_crypto_prices(_ISIN)
        verify(raw).request(...)


class TestCostReportSmoke:
    """Smoke tests for the cost report resource."""

    def test_sync_get_cost_estimation_calls_http(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        client = _make_sync(raw, {})
        client.cost_report.get_cost_estimation(_PORTFOLIO, _EXANTE)
        verify(raw).request(...)

    @pytest.mark.asyncio
    async def test_async_get_cost_estimation_calls_http(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        client = await _make_async(raw, {})
        await client.cost_report.get_cost_estimation(_PORTFOLIO, _EXANTE)
        verify(raw).request(...)


class TestAccountTransactionsSmoke:
    """Smoke tests for the account transactions resource."""

    def test_sync_get_account_transactions_calls_http(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        client = _make_sync(raw, _account_txns_json())
        client.account_transactions.get_account_transactions(_PORTFOLIO, _ACCOUNT)
        verify(raw).request(...)

    @pytest.mark.asyncio
    async def test_async_get_account_transactions_calls_http(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        client = await _make_async(raw, _account_txns_json())
        await client.account_transactions.get_account_transactions(_PORTFOLIO, _ACCOUNT)
        verify(raw).request(...)


class TestOrderModificationsSmoke:
    """Smoke tests for the order modifications resource."""

    def test_sync_get_modification_properties_calls_http(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        client = _make_sync(raw, _mod_props_json())
        client.order_modifications.get_modification_properties(_PORTFOLIO, _ORDER)
        verify(raw).request(...)

    @pytest.mark.asyncio
    async def test_async_get_modification_properties_calls_http(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        client = await _make_async(raw, _mod_props_json())
        await client.order_modifications.get_modification_properties(_PORTFOLIO, _ORDER)
        verify(raw).request(...)


class TestProfileSmoke:
    """Smoke tests for the profile resource."""

    def test_sync_get_account_numbers_calls_http(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        client = _make_sync(raw, _profile_json())
        client.profile.get_account_numbers()
        verify(raw).request(...)

    @pytest.mark.asyncio
    async def test_async_get_account_numbers_calls_http(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        client = await _make_async(raw, _profile_json())
        await client.profile.get_account_numbers()
        verify(raw).request(...)


class TestTransactionsSmoke:
    """Smoke tests for the transactions resource."""

    def test_sync_list_pending_calls_http(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        client = _make_sync(raw, [])
        client.transactions.list_pending()
        verify(raw).request(...)

    @pytest.mark.asyncio
    async def test_async_list_pending_calls_http(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        client = await _make_async(raw, [])
        await client.transactions.list_pending()
        verify(raw).request(...)


class TestHealthSmoke:
    """Smoke tests for the health resource."""

    def test_sync_check_calls_http(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        client = _make_sync(raw, {})
        client.health.check()
        verify(raw).request(...)

    @pytest.mark.asyncio
    async def test_async_check_calls_http(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        client = await _make_async(raw, {})
        await client.health.check()
        verify(raw).request(...)


class TestOrdersV2Smoke:
    """Smoke tests for the v2 orders resource."""

    def test_sync_get_open_orders_calls_http(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        client = _make_sync(raw, _orders_json())
        client.orders_v2.get_open_orders(_PORTFOLIO, _filters())
        verify(raw).request(...)

    @pytest.mark.asyncio
    async def test_async_get_open_orders_calls_http(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        client = await _make_async(raw, _orders_json())
        await client.orders_v2.get_open_orders(_PORTFOLIO, _filters())
        verify(raw).request(...)
