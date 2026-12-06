"""Tests for OAuth logout: token revocation and state clearing."""

import logging
import time
from typing import cast

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_sdk import AsyncOAuthClient, OAuthClient
from smartbroker_plus_sdk.exceptions import AuthenticationError, NetworkError
from .conftest import (
    authenticated_async_client,
    authenticated_sync_client,
    make_async_oauth_client,
    make_oauth_client,
    token_json,
)

TOKEN_URL = "https://auth.example.com/realms/test/protocol/openid-connect/token"
CLIENT_ID = "test_client"
CLIENT_SECRET = "test_secret"
LOGOUT_URL = "https://auth.example.com/realms/test/protocol/openid-connect/logout"
_UNREACHABLE_LOGOUT = (
    "POST /realms/{id}/protocol/openid-connect/logout failed: connect failed"
)
_OBSERVED_REFUSALS = [
    pytest.param(
        400,
        {"error": "invalid_grant", "error_description": "Invalid refresh token"},
        id="invalid-refresh-token",
    ),
    pytest.param(
        401,
        {
            "error": "unauthorized_client",
            "error_description": "Invalid client or Invalid client credentials",
        },
        id="wrong-client-secret",
    ),
]


class TestOAuthLogout:
    """Logout revokes tokens and clears internal state."""

    def test_logout_clears_tokens(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw_client)

        when(raw_client).post(...).thenReturn(httpx.Response(204))
        oauth.logout()

        assert oauth.access_token is None
        assert oauth.refresh_token is None

    def test_logout_leaves_the_session_reported_as_gone(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        when(time).monotonic().thenReturn(1000.0)
        oauth = authenticated_sync_client(raw_client)
        when(raw_client).post(...).thenReturn(httpx.Response(204))

        oauth.logout()

        assert oauth.is_token_expired is True
        assert oauth.bearer_is_stale() is True

    def test_fetching_a_token_after_logout_raises(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        when(time).monotonic().thenReturn(1000.0)
        oauth = authenticated_sync_client(raw_client)
        when(raw_client).post(...).thenReturn(httpx.Response(204))
        oauth.logout()

        with caplog.at_level(logging.WARNING):
            with pytest.raises(AuthenticationError):
                oauth.get_valid_access_token()

        assert "Refresh attempted without refresh token" in caplog.text

    def test_logout_sends_correct_request(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw_client)

        when(raw_client).post(...).thenReturn(httpx.Response(204))
        oauth.logout()

        verify(raw_client).post(
            LOGOUT_URL,
            data={
                "client_id": CLIENT_ID,
                "client_secret": CLIENT_SECRET,
                "refresh_token": "new_refresh",
            },
        )

    def test_logout_does_not_need_a_valid_access_token(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = make_oauth_client(raw_client)
        oauth.seed_tokens("stale_access", "live_refresh", expires_in=0)
        when(raw_client).post(...).thenReturn(httpx.Response(204))

        oauth.logout()

        verify(raw_client, times=1).post(...)
        verify(raw_client).post(
            LOGOUT_URL,
            data={
                "client_id": CLIENT_ID,
                "client_secret": CLIENT_SECRET,
                "refresh_token": "live_refresh",
            },
        )

    def test_logout_raises_without_tokens(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = make_oauth_client(raw_client)

        with caplog.at_level(logging.WARNING):
            with pytest.raises(AuthenticationError, match="No tokens available"):
                oauth.logout()

        assert "Logout attempted without tokens" in caplog.text

    @pytest.mark.parametrize(("status", "body"), _OBSERVED_REFUSALS)
    def test_an_observed_refusal_raises_the_plain_error_and_keeps_the_tokens(
        self, status: int, body: dict[str, str]
    ) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw_client)
        when(raw_client).post(...).thenReturn(httpx.Response(status, json=body))

        with pytest.raises(AuthenticationError) as exc_info:
            oauth.logout()

        assert exc_info.value.__class__ is AuthenticationError
        assert exc_info.value.status_code == status
        assert body["error_description"] in str(exc_info.value)
        assert (oauth.access_token, oauth.refresh_token) == (
            "new_access",
            "new_refresh",
        )

    def test_an_unreachable_logout_endpoint_names_its_redacted_shape(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw_client)
        when(raw_client).post(...).thenRaise(httpx.ConnectError("connect failed"))

        with pytest.raises(NetworkError) as exc_info:
            oauth.logout()

        assert str(exc_info.value) == _UNREACHABLE_LOGOUT

    def test_logout_uses_explicit_logout_url(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        custom_logout = "https://auth.example.com/custom/logout"
        oauth = OAuthClient(
            client=raw_client,
            token_url=TOKEN_URL,
            client_id=CLIENT_ID,
            client_secret=CLIENT_SECRET,
            logout_url=custom_logout,
        )
        when(raw_client).post(...).thenReturn(
            httpx.Response(200, json=token_json()),
        )
        oauth.exchange_authorization_code("code", "https://r.co", "v")

        when(raw_client).post(...).thenReturn(httpx.Response(204))
        oauth.logout()

        verify(raw_client).post(
            custom_logout,
            data={
                "client_id": CLIENT_ID,
                "client_secret": CLIENT_SECRET,
                "refresh_token": "new_refresh",
            },
        )

    def test_logout_emits_info_on_success(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw_client)
        when(raw_client).post(...).thenReturn(httpx.Response(204))

        with caplog.at_level(logging.INFO):
            oauth.logout()

        info_records = [r for r in caplog.records if r.levelno == logging.INFO]
        assert len(info_records) == 1
        assert info_records[0].getMessage() == "session terminated"


# ── Async: Exchange ──


class TestAsyncOAuthLogout:
    """Async: logout revokes tokens and clears state."""

    @pytest.mark.asyncio()
    async def test_logout_clears_tokens(self) -> None:
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = await authenticated_async_client(raw_client)

        when(raw_client).post(...).thenReturn(
            httpx.Response(204),
        )
        await oauth.logout()

        assert oauth.access_token is None
        assert oauth.refresh_token is None

    @pytest.mark.asyncio()
    async def test_logout_leaves_the_session_reported_as_gone(self) -> None:
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(time).monotonic().thenReturn(1000.0)
        oauth = await authenticated_async_client(raw_client)
        when(raw_client).post(...).thenReturn(httpx.Response(204))

        await oauth.logout()

        assert oauth.is_token_expired is True
        assert oauth.bearer_is_stale() is True

    @pytest.mark.asyncio()
    async def test_fetching_a_token_after_logout_raises(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(time).monotonic().thenReturn(1000.0)
        oauth = await authenticated_async_client(raw_client)
        when(raw_client).post(...).thenReturn(httpx.Response(204))
        await oauth.logout()

        with caplog.at_level(logging.WARNING):
            with pytest.raises(AuthenticationError):
                await oauth.get_valid_access_token()

        assert "Refresh attempted without refresh token" in caplog.text

    @pytest.mark.asyncio()
    async def test_logout_does_not_need_a_valid_access_token(self) -> None:
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = make_async_oauth_client(raw_client)
        oauth.seed_tokens("stale_access", "live_refresh", expires_in=0)
        when(raw_client).post(...).thenReturn(httpx.Response(204))

        await oauth.logout()

        verify(raw_client, times=1).post(...)
        verify(raw_client).post(
            LOGOUT_URL,
            data={
                "client_id": CLIENT_ID,
                "client_secret": CLIENT_SECRET,
                "refresh_token": "live_refresh",
            },
        )

    @pytest.mark.asyncio()
    async def test_logout_raises_without_tokens(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = make_async_oauth_client(raw_client)

        with caplog.at_level(logging.WARNING):
            with pytest.raises(AuthenticationError, match="No tokens available"):
                await oauth.logout()

        assert "Logout attempted without tokens" in caplog.text

    @pytest.mark.asyncio()
    @pytest.mark.parametrize(("status", "body"), _OBSERVED_REFUSALS)
    async def test_an_observed_refusal_raises_the_plain_error_and_keeps_the_tokens(
        self, status: int, body: dict[str, str]
    ) -> None:
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = await authenticated_async_client(raw_client)
        when(raw_client).post(...).thenReturn(httpx.Response(status, json=body))

        with pytest.raises(AuthenticationError) as exc_info:
            await oauth.logout()

        assert exc_info.value.__class__ is AuthenticationError
        assert exc_info.value.status_code == status
        assert body["error_description"] in str(exc_info.value)
        assert (oauth.access_token, oauth.refresh_token) == (
            "new_access",
            "new_refresh",
        )

    @pytest.mark.asyncio()
    async def test_an_unreachable_logout_endpoint_names_its_redacted_shape(
        self,
    ) -> None:
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = await authenticated_async_client(raw_client)
        when(raw_client).post(...).thenRaise(httpx.ConnectError("connect failed"))

        with pytest.raises(NetworkError) as exc_info:
            await oauth.logout()

        assert str(exc_info.value) == _UNREACHABLE_LOGOUT

    @pytest.mark.asyncio()
    async def test_logout_uses_explicit_logout_url(self) -> None:
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        custom_logout = "https://auth.example.com/custom/logout"
        oauth = AsyncOAuthClient(
            client=raw_client,
            token_url=TOKEN_URL,
            client_id=CLIENT_ID,
            client_secret=CLIENT_SECRET,
            logout_url=custom_logout,
        )
        when(raw_client).post(...).thenReturn(
            httpx.Response(200, json=token_json()),
        )
        await oauth.exchange_authorization_code("code", "https://r.co", "v")

        when(raw_client).post(...).thenReturn(
            httpx.Response(204),
        )
        await oauth.logout()

        verify(raw_client).post(
            custom_logout,
            data={
                "client_id": CLIENT_ID,
                "client_secret": CLIENT_SECRET,
                "refresh_token": "new_refresh",
            },
        )

    @pytest.mark.asyncio()
    async def test_logout_emits_info_on_success(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = await authenticated_async_client(raw_client)
        when(raw_client).post(...).thenReturn(httpx.Response(204))

        with caplog.at_level(logging.INFO):
            await oauth.logout()

        info_records = [r for r in caplog.records if r.levelno == logging.INFO]
        assert len(info_records) == 1
        assert info_records[0].getMessage() == "session terminated"


# ── Async: Auto-refresh ──
