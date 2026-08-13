"""Tests for the 401 cascade applied by the 2FA-guarded transports."""

# Exercises internal transport layer; retains internal imports per
# public-surface exception rule (see issue #45).

from typing import Awaitable, Callable, Optional

import pytest
from mockito import captor, mock, verify, when

from smartbroker_plus_sdk import (
    AsyncTwoFactorClient,
    AuthenticationError,
    TwoFactorAuthFailedError,
    TwoFactorClient,
)
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)
from smartbroker_plus_sdk._transport._two_factor_guard import (
    AsyncTwoFactorCascade,
    AsyncTwoFactorGuardOptions,
    AsyncTwoFactorGuardedHttpTransport,
    TwoFactorCascade,
    TwoFactorGuardOptions,
    TwoFactorGuardedHttpTransport,
)
from tests.transport.conftest import SampleModel

_BEARER = "bearer-tok"
_REFRESHED_BEARER = "bearer-tok-refreshed"
_TOKEN_ID = "2fa-token-id"
_PATH = "/b2b/api/v1/portfolios/P1/orders/create/basic"
_POLL = 1.0
_TIMEOUT = 60.0

_AsyncBearerSource = Callable[[], Awaitable[str]]


def _two_factor_source(bearer: str) -> str:
    return _TOKEN_ID


def _bearer_fresh() -> bool:
    return False


def _bearer_stale() -> bool:
    return True


async def _async_bearer() -> str:
    return _BEARER


async def _async_two_factor_source(bearer: str) -> str:
    return _TOKEN_ID


class _RotatingBearer:
    """Bearer source whose value changes when its refresher runs.

    Stands in for the OAuth session: the guard must read the bearer
    again after a refresh, so a retry that reuses the first read is
    observable in the ``Authorization`` header the transport receives.
    """

    def __init__(self) -> None:
        self.refreshes = 0
        self.value = _BEARER

    def read(self) -> str:
        return self.value

    async def read_async(self) -> str:
        return self.value

    def refresh(self) -> None:
        self.refreshes += 1
        self.value = _REFRESHED_BEARER

    async def refresh_async(self) -> None:
        self.refresh()


def _authorizations(headers) -> list[str]:
    return [sent["Authorization"] for sent in headers.all_values]


def _make_guard(
    http: HttpTransport,
    cascade: Optional[TwoFactorCascade] = None,
    bearer_source: Optional[Callable[[], str]] = None,
) -> TwoFactorGuardedHttpTransport:
    return TwoFactorGuardedHttpTransport(
        http=http,
        two_factor=mock(TwoFactorClient),
        bearer_source=bearer_source or (lambda: _BEARER),
        options=TwoFactorGuardOptions(
            poll_interval=_POLL,
            timeout=_TIMEOUT,
            two_factor_source=_two_factor_source,
            cascade=cascade,
        ),
    )


def _make_async_guard(
    http: AsyncHttpTransport,
    cascade: Optional[AsyncTwoFactorCascade] = None,
    bearer_source: Optional[_AsyncBearerSource] = None,
) -> AsyncTwoFactorGuardedHttpTransport:
    return AsyncTwoFactorGuardedHttpTransport(
        http=http,
        two_factor=mock(AsyncTwoFactorClient),
        bearer_source=bearer_source or _async_bearer,
        options=AsyncTwoFactorGuardOptions(
            poll_interval=_POLL,
            timeout=_TIMEOUT,
            two_factor_source=_async_two_factor_source,
            cascade=cascade,
        ),
    )


class TestSyncCascade:
    def test_fresh_bearer_refreshes_once_and_returns_model_on_retry(self, unstub):
        expected = SampleModel(name="x", value=1)
        http = mock(HttpTransport)
        when(http).request(...).thenRaise(AuthenticationError("401")).thenReturn(
            expected
        )
        bearer = _RotatingBearer()
        headers = captor()

        guard = _make_guard(
            http,
            TwoFactorCascade(
                bearer_is_stale=_bearer_fresh,
                bearer_refresher=bearer.refresh,
            ),
            bearer_source=bearer.read,
        )

        assert guard.request("POST", _PATH, response_model=SampleModel) == expected
        assert bearer.refreshes == 1
        verify(http, times=2).request(
            "POST",
            _PATH,
            response_model=SampleModel,
            json_body=None,
            query_params=None,
            headers=headers,
        )
        assert _authorizations(headers) == [
            f"Bearer {_BEARER}",
            f"Bearer {_REFRESHED_BEARER}",
        ]

    def test_void_request_refreshes_once_and_retries_successfully(self, unstub):
        http = mock(HttpTransport)
        when(http).request_void(...).thenRaise(AuthenticationError("401")).thenReturn(
            None
        )
        refreshes: list[int] = []

        guard = _make_guard(
            http,
            TwoFactorCascade(
                bearer_is_stale=_bearer_fresh,
                bearer_refresher=lambda: refreshes.append(1),
            ),
        )

        guard.request_void("DELETE", _PATH)

        assert len(refreshes) == 1
        verify(http, times=2).request_void(...)

    def test_stale_bearer_fails_without_calling_the_refresher(self, unstub):
        http = mock(HttpTransport)
        when(http).request_void(...).thenRaise(AuthenticationError("401"))
        refreshes: list[int] = []

        guard = _make_guard(
            http,
            TwoFactorCascade(
                bearer_is_stale=_bearer_stale,
                bearer_refresher=lambda: refreshes.append(1),
            ),
        )

        with pytest.raises(TwoFactorAuthFailedError):
            guard.request_void("DELETE", _PATH)

        assert refreshes == []
        verify(http, times=1).request_void(...)

    def test_persistent_401_refreshes_and_retries_exactly_once_then_fails(self, unstub):
        http = mock(HttpTransport)
        when(http).request_void(...).thenRaise(AuthenticationError("401"))
        refreshes: list[int] = []

        guard = _make_guard(
            http,
            TwoFactorCascade(
                bearer_is_stale=_bearer_fresh,
                bearer_refresher=lambda: refreshes.append(1),
            ),
        )

        with pytest.raises(TwoFactorAuthFailedError):
            guard.request_void("DELETE", _PATH)

        assert len(refreshes) == 1
        verify(http, times=2).request_void(...)

    def test_without_a_cascade_bundle_the_401_surfaces_unchanged(self, unstub):
        http = mock(HttpTransport)
        when(http).request_void(...).thenRaise(AuthenticationError("401"))

        guard = _make_guard(http)

        with pytest.raises(AuthenticationError):
            guard.request_void("DELETE", _PATH)

        verify(http, times=1).request_void(...)


class TestAsyncCascade:
    @pytest.mark.asyncio
    async def test_fresh_bearer_refreshes_once_and_returns_model_on_retry(self, unstub):
        expected = SampleModel(name="x", value=1)
        http = mock(AsyncHttpTransport)
        when(http).request(...).thenRaise(AuthenticationError("401")).thenReturn(
            expected
        )
        bearer = _RotatingBearer()
        headers = captor()

        guard = _make_async_guard(
            http,
            AsyncTwoFactorCascade(
                bearer_is_stale=_bearer_fresh,
                bearer_refresher=bearer.refresh_async,
            ),
            bearer_source=bearer.read_async,
        )

        actual = await guard.request("POST", _PATH, response_model=SampleModel)

        assert actual == expected
        assert bearer.refreshes == 1
        verify(http, times=2).request(
            "POST",
            _PATH,
            response_model=SampleModel,
            json_body=None,
            query_params=None,
            headers=headers,
        )
        assert _authorizations(headers) == [
            f"Bearer {_BEARER}",
            f"Bearer {_REFRESHED_BEARER}",
        ]

    @pytest.mark.asyncio
    async def test_void_request_refreshes_once_and_retries_successfully(self, unstub):
        http = mock(AsyncHttpTransport)
        when(http).request_void(...).thenRaise(AuthenticationError("401")).thenReturn(
            None
        )
        refreshes: list[int] = []

        async def refresher() -> None:
            refreshes.append(1)

        guard = _make_async_guard(
            http,
            AsyncTwoFactorCascade(
                bearer_is_stale=_bearer_fresh,
                bearer_refresher=refresher,
            ),
        )

        await guard.request_void("DELETE", _PATH)

        assert len(refreshes) == 1
        verify(http, times=2).request_void(...)

    @pytest.mark.asyncio
    async def test_stale_bearer_fails_without_calling_the_refresher(self, unstub):
        http = mock(AsyncHttpTransport)
        when(http).request_void(...).thenRaise(AuthenticationError("401"))
        refreshes: list[int] = []

        async def refresher() -> None:
            refreshes.append(1)

        guard = _make_async_guard(
            http,
            AsyncTwoFactorCascade(
                bearer_is_stale=_bearer_stale,
                bearer_refresher=refresher,
            ),
        )

        with pytest.raises(TwoFactorAuthFailedError):
            await guard.request_void("DELETE", _PATH)

        assert refreshes == []
        verify(http, times=1).request_void(...)

    @pytest.mark.asyncio
    async def test_persistent_401_refreshes_and_retries_exactly_once_then_fails(
        self, unstub
    ):
        http = mock(AsyncHttpTransport)
        when(http).request_void(...).thenRaise(AuthenticationError("401"))
        refreshes: list[int] = []

        async def refresher() -> None:
            refreshes.append(1)

        guard = _make_async_guard(
            http,
            AsyncTwoFactorCascade(
                bearer_is_stale=_bearer_fresh,
                bearer_refresher=refresher,
            ),
        )

        with pytest.raises(TwoFactorAuthFailedError):
            await guard.request_void("DELETE", _PATH)

        assert len(refreshes) == 1
        verify(http, times=2).request_void(...)

    @pytest.mark.asyncio
    async def test_without_a_cascade_bundle_the_401_surfaces_unchanged(self, unstub):
        http = mock(AsyncHttpTransport)
        when(http).request_void(...).thenRaise(AuthenticationError("401"))

        guard = _make_async_guard(http)

        with pytest.raises(AuthenticationError):
            await guard.request_void("DELETE", _PATH)

        verify(http, times=1).request_void(...)
