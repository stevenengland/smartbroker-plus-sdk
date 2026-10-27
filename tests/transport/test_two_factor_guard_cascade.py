"""Tests for the 401 cascade applied by the 2FA-guarded transports."""

# Exercises internal transport layer; retains internal imports per
# public-surface exception rule (see issue #45).

from typing import Awaitable, Callable, Optional, cast

import httpx
import pytest
from mockito import captor, mock, verify, when

from smartbroker_plus_sdk import (
    AsyncOAuthClient,
    AsyncTwoFactorClient,
    AuthenticationError,
    OAuthClient,
    ServerError,
    TwoFactorAuthFailedError,
    TwoFactorClient,
)
from smartbroker_plus_sdk._transport._auth_policy import (
    AsyncNoAuthPolicy,
    NoAuthPolicy,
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


_TOKEN_URL = "https://auth.example.com/realms/test/protocol/openid-connect/token"
_EXPIRED_ON_ARRIVAL = {
    "access_token": "issued-access",
    "refresh_token": "issued-refresh",
    "expires_in": 0,
    "token_type": "Bearer",
}
_MAINTENANCE_PAGE = httpx.Response(
    503,
    content=b"<html><body>Down for maintenance</body></html>",
    headers={"content-type": "text/html"},
)


def _oauth_needing_refresh(raw: httpx.Client) -> OAuthClient:
    when(raw).post(...).thenReturn(httpx.Response(200, json=_EXPIRED_ON_ARRIVAL))
    oauth = OAuthClient(
        client=raw,
        token_url=_TOKEN_URL,
        client_id="test_client",
        client_secret="test_secret",  # pragma: allowlist secret
    )
    oauth.exchange_authorization_code("code", "https://r.co", "v")
    when(raw).post(...).thenReturn(_MAINTENANCE_PAGE)
    return oauth


async def _async_oauth_needing_refresh(raw: httpx.AsyncClient) -> AsyncOAuthClient:
    when(raw).post(...).thenReturn(httpx.Response(200, json=_EXPIRED_ON_ARRIVAL))
    oauth = AsyncOAuthClient(
        client=raw,
        token_url=_TOKEN_URL,
        client_id="test_client",
        client_secret="test_secret",  # pragma: allowlist secret
    )
    await oauth.exchange_authorization_code("code", "https://r.co", "v")
    when(raw).post(...).thenReturn(_MAINTENANCE_PAGE)
    return oauth


class TestLazyRefreshServerFault:
    """A token-endpoint outage during the lazy refresh is not a 2FA failure.

    The guard resolves the bearer inside the guarded attempt, so the
    cascade sees whatever the refresh raised. A 5xx there is a ServerError
    and passes the cascade untouched instead of being blamed on the 2FA
    token.
    """

    def test_server_fault_during_lazy_refresh_is_a_server_error(self, unstub):
        token_raw = cast(httpx.Client, mock(httpx.Client))
        api_raw = cast(httpx.Client, mock(httpx.Client))
        oauth = _oauth_needing_refresh(token_raw)
        guard = _make_guard(
            HttpTransport(client=api_raw, auth=NoAuthPolicy()),
            TwoFactorCascade(
                bearer_is_stale=oauth.bearer_is_stale,
                bearer_refresher=oauth.refresh_access_token,
            ),
            bearer_source=oauth.get_valid_access_token,
        )

        with pytest.raises(ServerError) as caught:
            guard.request_void("DELETE", _PATH)

        assert caught.value.status_code == 503
        verify(token_raw, times=2).post(...)  # the code exchange, then one refresh
        verify(api_raw, times=0).request(...)

    @pytest.mark.asyncio()
    async def test_async_server_fault_during_lazy_refresh_is_a_server_error(
        self, unstub
    ):
        token_raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        api_raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = await _async_oauth_needing_refresh(token_raw)
        guard = _make_async_guard(
            AsyncHttpTransport(client=api_raw, auth=AsyncNoAuthPolicy()),
            AsyncTwoFactorCascade(
                bearer_is_stale=oauth.bearer_is_stale,
                bearer_refresher=oauth.refresh_access_token,
            ),
            bearer_source=oauth.get_valid_access_token,
        )

        with pytest.raises(ServerError) as caught:
            await guard.request_void("DELETE", _PATH)

        assert caught.value.status_code == 503
        verify(token_raw, times=2).post(...)  # the code exchange, then one refresh
        verify(api_raw, times=0).request(...)
