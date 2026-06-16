"""Tests for the 401 cascade on 2FA-guarded order endpoints."""

from typing import cast

import pytest
from mockito import mock, verify, when

from smartbroker_plus_sdk import AuthenticationError, TwoFactorAuthFailedError
from smartbroker_plus_sdk._resources._orders import Orders as OrdersResource
from smartbroker_plus_sdk._resources._orders_async import AsyncOrders
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)
from smartbroker_plus_sdk._transport._auth_policy import ApiKeyBearerPolicy
from smartbroker_plus_sdk._transport._two_factor_guard import (
    AsyncTwoFactorGuardedHttpTransport,
    TwoFactorGuardedHttpTransport,
)

_API_KEY = "key"
_BEARER = "tok"
_PORTFOLIO = "P-1"
_ORDER_NUMBER = "ORD-001"


def _bearer_stale() -> bool:
    return True


def _bearer_fresh() -> bool:
    return False


def _sync_orders_with_cascade(
    guard: TwoFactorGuardedHttpTransport,
    bearer_is_stale: object,
    bearer_refresher: object,
) -> OrdersResource:
    import httpx

    raw = mock(httpx.Client)
    return OrdersResource(
        HttpTransport(client=raw, auth=ApiKeyBearerPolicy(_API_KEY, lambda: _BEARER)),
        http_guard=guard,
        bearer_is_stale=bearer_is_stale,  # type: ignore[arg-type]
        bearer_refresher=bearer_refresher,  # type: ignore[arg-type]
    )


def _async_orders_with_cascade(
    guard: AsyncTwoFactorGuardedHttpTransport,
    bearer_is_stale: object,
    bearer_refresher: object,
) -> AsyncOrders:
    import httpx

    raw = mock(httpx.AsyncClient)
    return AsyncOrders(
        AsyncHttpTransport(client=raw, auth=mock()),
        http_guard=guard,
        bearer_is_stale=bearer_is_stale,  # type: ignore[arg-type]
        bearer_refresher=bearer_refresher,  # type: ignore[arg-type]
    )


class TestSyncOrdersCascade:
    def test_bearer_stale_raises_two_factor_auth_failed_error(self) -> None:
        guard = cast(TwoFactorGuardedHttpTransport, mock(TwoFactorGuardedHttpTransport))
        when(guard).request_void(...).thenRaise(AuthenticationError("401"))

        orders = _sync_orders_with_cascade(
            guard=guard,
            bearer_is_stale=_bearer_stale,
            bearer_refresher=lambda: None,
        )

        with pytest.raises(TwoFactorAuthFailedError):
            orders.cancel(_PORTFOLIO, _ORDER_NUMBER)

    def test_bearer_stale_does_not_call_refresher(self) -> None:
        guard = cast(TwoFactorGuardedHttpTransport, mock(TwoFactorGuardedHttpTransport))
        when(guard).request_void(...).thenRaise(AuthenticationError("401"))

        refreshed: list[int] = []
        orders = _sync_orders_with_cascade(
            guard=guard,
            bearer_is_stale=_bearer_stale,
            bearer_refresher=lambda: refreshed.append(1),
        )

        with pytest.raises(TwoFactorAuthFailedError):
            orders.cancel(_PORTFOLIO, _ORDER_NUMBER)

        assert refreshed == []

    def test_bearer_fresh_refreshes_and_retries_on_persistent_401(self) -> None:
        guard = cast(TwoFactorGuardedHttpTransport, mock(TwoFactorGuardedHttpTransport))
        when(guard).request_void(...).thenRaise(AuthenticationError("401")).thenRaise(
            AuthenticationError("401")
        )

        refreshed: list[int] = []
        orders = _sync_orders_with_cascade(
            guard=guard,
            bearer_is_stale=_bearer_fresh,
            bearer_refresher=lambda: refreshed.append(1),
        )

        with pytest.raises(TwoFactorAuthFailedError):
            orders.cancel(_PORTFOLIO, _ORDER_NUMBER)

        assert len(refreshed) == 1
        verify(guard, times=2).request_void(...)

    def test_bearer_fresh_retry_succeeds_no_exception(self) -> None:
        guard = cast(TwoFactorGuardedHttpTransport, mock(TwoFactorGuardedHttpTransport))
        when(guard).request_void(...).thenRaise(AuthenticationError("401")).thenReturn(
            None
        )

        orders = _sync_orders_with_cascade(
            guard=guard,
            bearer_is_stale=_bearer_fresh,
            bearer_refresher=lambda: None,
        )

        orders.cancel(_PORTFOLIO, _ORDER_NUMBER)  # no exception

        verify(guard, times=2).request_void(...)


class TestAsyncOrdersCascade:
    @pytest.mark.asyncio
    async def test_bearer_stale_raises_two_factor_auth_failed_error(self) -> None:
        guard = cast(
            AsyncTwoFactorGuardedHttpTransport,
            mock(AsyncTwoFactorGuardedHttpTransport),
        )
        when(guard).request_void(...).thenRaise(AuthenticationError("401"))

        orders = _async_orders_with_cascade(
            guard=guard,
            bearer_is_stale=_bearer_stale,
            bearer_refresher=_noop_coroutine,
        )

        with pytest.raises(TwoFactorAuthFailedError):
            await orders.cancel(_PORTFOLIO, _ORDER_NUMBER)

    @pytest.mark.asyncio
    async def test_bearer_fresh_refreshes_and_retries_on_persistent_401(self) -> None:
        guard = cast(
            AsyncTwoFactorGuardedHttpTransport,
            mock(AsyncTwoFactorGuardedHttpTransport),
        )
        when(guard).request_void(...).thenRaise(AuthenticationError("401")).thenRaise(
            AuthenticationError("401")
        )

        refreshed: list[int] = []

        async def async_refresher() -> None:
            refreshed.append(1)

        orders = _async_orders_with_cascade(
            guard=guard,
            bearer_is_stale=_bearer_fresh,
            bearer_refresher=async_refresher,
        )

        with pytest.raises(TwoFactorAuthFailedError):
            await orders.cancel(_PORTFOLIO, _ORDER_NUMBER)

        assert len(refreshed) == 1
        verify(guard, times=2).request_void(...)

    @pytest.mark.asyncio
    async def test_bearer_fresh_retry_succeeds_no_exception(self) -> None:
        guard = cast(
            AsyncTwoFactorGuardedHttpTransport,
            mock(AsyncTwoFactorGuardedHttpTransport),
        )
        when(guard).request_void(...).thenRaise(AuthenticationError("401")).thenReturn(
            None
        )

        orders = _async_orders_with_cascade(
            guard=guard,
            bearer_is_stale=_bearer_fresh,
            bearer_refresher=_noop_coroutine,
        )

        await orders.cancel(_PORTFOLIO, _ORDER_NUMBER)  # no exception

        verify(guard, times=2).request_void(...)


async def _noop_coroutine() -> None:
    """No-op async callable used as a refresher stub in tests."""
