"""Every resource refreshes the bearer ahead of expiry and sends it alone.

The access token is refreshed once it is inside the 60-second safety margin,
before the request leaves, for an ordinary resource and an order resource
alike. Order requests carry nothing but that bearer, and a 401 on them is an
ordinary authentication failure that is never replayed.
"""

from typing import cast

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_sdk import (
    AsyncSmartbrokerClient,
    AuthenticationError,
    SmartbrokerClient,
)

_BASE_URL = "https://api.example.com"
_TOKEN_URL = "https://auth.example.com/realms/test/protocol/openid-connect/token"
_CLIENT_ID = "client-id-value"
_SECRET = "secret-value"
_OLD_ACCESS = "access-old"
_NEW_ACCESS = "access-new"
_REFRESH = "refresh-value"
_INSIDE_MARGIN = 30
_OUTSIDE_MARGIN = 120
_PORTFOLIO = "P-1"
_ORDER_NUMBER = "ORD-001"
_PORTFOLIOS_PATH = "/b2b/api/v1/portfolios"
_CANCEL_PATH = f"/b2b/api/v1/portfolios/{_PORTFOLIO}/orders/{_ORDER_NUMBER}"


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _token_reply() -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "access_token": _NEW_ACCESS,
            "refresh_token": _REFRESH,
            "expires_in": 180,
            "token_type": "Bearer",
        },
    )


def _reply(method: str, path: str, status: int, json: object = None) -> httpx.Response:
    return httpx.Response(
        status, json=json, request=httpx.Request(method, f"{_BASE_URL}{path}")
    )


def _sync_client(raw: httpx.Client, expires_in: float) -> SmartbrokerClient:
    client = SmartbrokerClient(
        base_url=_BASE_URL,
        token_url=_TOKEN_URL,
        client_id=_CLIENT_ID,
        client_secret=_SECRET,
        httpx_client=raw,
    )
    client.set_credentials(_OLD_ACCESS, _REFRESH, expires_in)
    return client


def _async_client(raw: httpx.AsyncClient, expires_in: float) -> AsyncSmartbrokerClient:
    client = AsyncSmartbrokerClient(
        base_url=_BASE_URL,
        token_url=_TOKEN_URL,
        client_id=_CLIENT_ID,
        client_secret=_SECRET,
        httpx_client=raw,
    )
    client.set_credentials(_OLD_ACCESS, _REFRESH, expires_in)
    return client


def _stub_cancel(raw: object, status: int) -> None:
    when(raw).request(...).thenReturn(_reply("DELETE", _CANCEL_PATH, status))


def _stub_portfolios(raw: object) -> None:
    when(raw).request(...).thenReturn(_reply("GET", _PORTFOLIOS_PATH, 200, json=[]))


def _verify_sent(raw: object, method: str, path: str, token: str) -> None:
    verify(raw).request(method, path, headers=_bearer(token), json=None, params=None)


class TestSyncBearerRefresh:
    """Sync client: refresh inside the margin, one bearer transport."""

    def test_an_ordinary_resource_refreshes_inside_the_margin(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).post(...).thenReturn(_token_reply())
        _stub_portfolios(raw)

        _sync_client(raw, _INSIDE_MARGIN).portfolios.get_portfolios()

        _verify_sent(raw, "GET", _PORTFOLIOS_PATH, _NEW_ACCESS)

    def test_an_order_resource_refreshes_inside_the_margin(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).post(...).thenReturn(_token_reply())
        _stub_cancel(raw, 204)

        _sync_client(raw, _INSIDE_MARGIN).orders.cancel(_PORTFOLIO, _ORDER_NUMBER)

        _verify_sent(raw, "DELETE", _CANCEL_PATH, _NEW_ACCESS)

    def test_a_bearer_outside_the_margin_is_sent_unrefreshed(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        _stub_cancel(raw, 204)

        _sync_client(raw, _OUTSIDE_MARGIN).orders.cancel(_PORTFOLIO, _ORDER_NUMBER)

        _verify_sent(raw, "DELETE", _CANCEL_PATH, _OLD_ACCESS)
        verify(raw, times=0).post(...)

    def test_a_401_on_an_order_raises_without_a_replay(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        _stub_cancel(raw, 401)
        client = _sync_client(raw, _OUTSIDE_MARGIN)

        with pytest.raises(AuthenticationError):
            client.orders.cancel(_PORTFOLIO, _ORDER_NUMBER)

        verify(raw, times=1).request(...)
        verify(raw, times=0).post(...)


class TestAsyncBearerRefresh:
    """Async client: refresh inside the margin, one bearer transport."""

    @pytest.mark.asyncio
    async def test_an_ordinary_resource_refreshes_inside_the_margin(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).post(...).thenReturn(_token_reply())
        _stub_portfolios(raw)

        await _async_client(raw, _INSIDE_MARGIN).portfolios.get_portfolios()

        _verify_sent(raw, "GET", _PORTFOLIOS_PATH, _NEW_ACCESS)

    @pytest.mark.asyncio
    async def test_an_order_resource_refreshes_inside_the_margin(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).post(...).thenReturn(_token_reply())
        _stub_cancel(raw, 204)

        await _async_client(raw, _INSIDE_MARGIN).orders.cancel(
            _PORTFOLIO, _ORDER_NUMBER
        )

        _verify_sent(raw, "DELETE", _CANCEL_PATH, _NEW_ACCESS)

    @pytest.mark.asyncio
    async def test_a_bearer_outside_the_margin_is_sent_unrefreshed(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        _stub_cancel(raw, 204)

        await _async_client(raw, _OUTSIDE_MARGIN).orders.cancel(
            _PORTFOLIO, _ORDER_NUMBER
        )

        _verify_sent(raw, "DELETE", _CANCEL_PATH, _OLD_ACCESS)
        verify(raw, times=0).post(...)

    @pytest.mark.asyncio
    async def test_a_401_on_an_order_raises_without_a_replay(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        _stub_cancel(raw, 401)
        client = _async_client(raw, _OUTSIDE_MARGIN)

        with pytest.raises(AuthenticationError):
            await client.orders.cancel(_PORTFOLIO, _ORDER_NUMBER)

        verify(raw, times=1).request(...)
        verify(raw, times=0).post(...)
