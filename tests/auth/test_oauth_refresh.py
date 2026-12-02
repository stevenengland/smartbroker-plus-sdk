"""Tests for OAuth token refresh, auto-refresh and the credentials hook."""

import logging
import time
from typing import cast

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_sdk.exceptions import (
    AuthenticationError,
    SessionInvalidCause,
    SessionInvalidError,
)
from .conftest import (
    CLIENT_ID,
    CLIENT_SECRET,
    TOKEN_URL,
    authenticated_async_client,
    authenticated_sync_client,
    make_async_oauth_client,
    make_oauth_client,
    token_json,
)


class TestOAuthRefreshToken:
    """Refresh the access token using the stored refresh token."""

    def test_refresh_updates_tokens(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw_client)

        refreshed_json = {
            "access_token": "refreshed_access",
            "refresh_token": "refreshed_refresh",
            "expires_in": 600,
            "token_type": "Bearer",
        }
        when(raw_client).post(...).thenReturn(
            httpx.Response(200, json=refreshed_json),
        )

        result = oauth.refresh_access_token()

        assert result.access_token == "refreshed_access"
        assert oauth.access_token == "refreshed_access"
        assert oauth.refresh_token == "refreshed_refresh"

    def test_refresh_sends_correct_form_data(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw_client)

        when(raw_client).post(...).thenReturn(
            httpx.Response(200, json=token_json()),
        )
        oauth.refresh_access_token()

        verify(raw_client).post(
            TOKEN_URL,
            data={
                "grant_type": "refresh_token",
                "refresh_token": "new_refresh",
                "client_id": CLIENT_ID,
                "client_secret": CLIENT_SECRET,
            },
        )

    def test_refresh_raises_without_stored_token(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = make_oauth_client(raw_client)

        with caplog.at_level(logging.WARNING):
            with pytest.raises(AuthenticationError, match="No refresh token"):
                oauth.refresh_access_token()

        assert "Refresh attempted without refresh token" in caplog.text

    def test_refresh_raises_on_an_empty_seeded_refresh_token(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = make_oauth_client(raw_client)
        oauth.seed_tokens(access_token="a", refresh_token="", expires_in=300)

        with caplog.at_level(logging.WARNING):
            with pytest.raises(AuthenticationError, match="No refresh token available"):
                oauth.refresh_access_token()

        assert "Refresh attempted without refresh token" in caplog.text
        verify(raw_client, times=0).post(...)

    def test_refresh_raises_on_server_error(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw_client)

        error_json = {
            "error": "invalid_grant",
            "error_description": "Token expired",
        }
        when(raw_client).post(...).thenReturn(
            httpx.Response(400, json=error_json),
        )

        with pytest.raises(SessionInvalidError, match="invalid_grant") as exc_info:
            oauth.refresh_access_token()
        assert exc_info.value.cause == SessionInvalidCause.UNKNOWN

    def test_refresh_emits_info_on_success(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw_client)
        when(raw_client).post(...).thenReturn(httpx.Response(200, json=token_json()))

        with caplog.at_level(logging.INFO):
            oauth.refresh_access_token()

        info_records = [r for r in caplog.records if r.levelno == logging.INFO]
        assert len(info_records) == 1
        assert (
            info_records[0].getMessage() == "access token refreshed (expires in 300s)"
        )

    @pytest.mark.asyncio()
    async def test_async_refresh_raises_session_invalid_on_invalid_grant(
        self,
    ) -> None:
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = await authenticated_async_client(raw_client)

        error_json = {
            "error": "invalid_grant",
            "error_description": "Token expired",
        }
        when(raw_client).post(...).thenReturn(
            httpx.Response(400, json=error_json),
        )

        with pytest.raises(SessionInvalidError, match="invalid_grant") as exc_info:
            await oauth.refresh_access_token()
        assert exc_info.value.cause == SessionInvalidCause.UNKNOWN

    def test_refresh_classifies_server_session_revoked(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw_client)

        error_json = {
            "error": "invalid_grant",
            "error_description": "Session not active",
        }
        when(raw_client).post(...).thenReturn(
            httpx.Response(400, json=error_json),
        )

        with pytest.raises(SessionInvalidError) as exc_info:
            oauth.refresh_access_token()
        assert exc_info.value.cause == SessionInvalidCause.SERVER_SESSION_REVOKED

    def test_refresh_classifies_unknown_when_description_missing(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw_client)

        when(raw_client).post(...).thenReturn(
            httpx.Response(400, json={"error": "invalid_grant"}),
        )

        with pytest.raises(SessionInvalidError) as exc_info:
            oauth.refresh_access_token()
        assert exc_info.value.cause == SessionInvalidCause.UNKNOWN

    def test_refresh_classifies_the_observed_inactive_token_as_jwt_expired(
        self,
    ) -> None:
        # Given the rejection observed in sandbox against an aged-out token
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw_client)
        error_json = {
            "error": "invalid_grant",
            "error_description": "Token is not active",
        }
        when(raw_client).post(...).thenReturn(httpx.Response(400, json=error_json))

        # When the refresh grant is attempted
        with pytest.raises(SessionInvalidError) as exc_info:
            oauth.refresh_access_token()

        # Then the cause is no longer reported as unknown
        assert exc_info.value.cause == SessionInvalidCause.REFRESH_JWT_EXPIRED

    def test_refresh_leaves_unrecognised_descriptions_unknown(self) -> None:
        """Only the two observed wire phrasings classify; nothing else does."""
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw_client)

        for description in ("Token expired", "Refresh token expired", "", None):
            body: dict[str, object] = {"error": "invalid_grant"}
            if description is not None:
                body["error_description"] = description
            when(raw_client).post(...).thenReturn(httpx.Response(400, json=body))
            with pytest.raises(SessionInvalidError) as exc_info:
                oauth.refresh_access_token()
            assert exc_info.value.cause == SessionInvalidCause.UNKNOWN


# ── Sync: Auto-refresh ──


class TestOAuthAutoRefresh:
    """Auto-refresh: get_valid_access_token refreshes when token expired."""

    def test_is_token_expired_true_when_no_token(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = make_oauth_client(raw_client)
        assert oauth.is_token_expired is True

    def test_is_token_expired_false_right_after_exchange(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        when(time).monotonic().thenReturn(1000.0)
        oauth = authenticated_sync_client(raw_client)
        assert oauth.is_token_expired is False

    def test_is_token_expired_true_after_expiry(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        when(time).monotonic().thenReturn(1000.0)
        oauth = authenticated_sync_client(raw_client)
        when(time).monotonic().thenReturn(1301.0)
        assert oauth.is_token_expired is True

    def test_get_valid_access_token_returns_token_when_valid(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        when(time).monotonic().thenReturn(1000.0)
        oauth = authenticated_sync_client(raw_client)
        assert oauth.get_valid_access_token() == "new_access"

    def test_get_valid_access_token_refreshes_when_expired(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        when(time).monotonic().thenReturn(1000.0)
        oauth = authenticated_sync_client(raw_client)

        when(time).monotonic().thenReturn(1301.0)
        refreshed = {
            "access_token": "refreshed_access",
            "refresh_token": "refreshed_refresh",
            "expires_in": 600,
            "token_type": "Bearer",
        }
        when(raw_client).post(...).thenReturn(
            httpx.Response(200, json=refreshed),
        )

        result = oauth.get_valid_access_token()

        assert result == "refreshed_access"
        assert oauth.access_token == "refreshed_access"

    def test_get_valid_access_token_raises_when_unauthenticated(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = make_oauth_client(raw_client)

        with caplog.at_level(logging.WARNING):
            with pytest.raises(AuthenticationError, match="No refresh token"):
                oauth.get_valid_access_token()

        assert "Refresh attempted without refresh token" in caplog.text

    def test_get_valid_access_token_returns_a_seeded_unexpired_token(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        when(time).monotonic().thenReturn(1000.0)
        oauth = make_oauth_client(raw_client)
        oauth.seed_tokens("seeded_access", "seeded_refresh", 300)

        assert oauth.get_valid_access_token() == "seeded_access"

    def test_get_valid_access_token_raises_on_an_empty_seeded_token(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        when(time).monotonic().thenReturn(1000.0)
        oauth = make_oauth_client(raw_client)
        oauth.seed_tokens("", "seeded_refresh", 300)

        with pytest.raises(AuthenticationError, match="No access token"):
            oauth.get_valid_access_token()


class TestOAuthCredentialsHook:
    """Sync: credentials that become current reach the subscribed owner."""

    def test_implicit_refresh_notifies_the_subscriber(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        when(time).monotonic().thenReturn(1000.0)
        oauth = authenticated_sync_client(raw_client)
        rotations: list[tuple[str, str, float]] = []
        oauth.register_credentials_hook(
            lambda access, refresh, expires_in: rotations.append(
                (access, refresh, expires_in),
            ),
        )

        when(time).monotonic().thenReturn(1301.0)
        when(raw_client).post(...).thenReturn(
            httpx.Response(
                200,
                json={
                    "access_token": "refreshed_access",
                    "refresh_token": "refreshed_refresh",
                    "expires_in": 600,
                    "token_type": "Bearer",
                },
            ),
        )
        oauth.get_valid_access_token()

        assert rotations == [("refreshed_access", "refreshed_refresh", 600)]

    def test_a_failing_subscriber_does_not_fail_the_refresh(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw_client)

        def _explode(access: str, refresh: str, expires_in: float) -> None:
            raise OSError("disk full writing the token cache")

        oauth.register_credentials_hook(_explode)

        with caplog.at_level(logging.WARNING):
            result = oauth.refresh_access_token()

        assert result.access_token == "new_access"
        assert oauth.access_token == "new_access"

    def test_a_failing_subscriber_is_reported_without_credential_material(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw_client)

        def _explode(access: str, refresh: str, expires_in: float) -> None:
            raise OSError(f"cannot write {access} / {refresh}")

        oauth.register_credentials_hook(_explode)

        with caplog.at_level(logging.WARNING):
            oauth.refresh_access_token()

        warnings = [rec for rec in caplog.records if rec.levelno == logging.WARNING]
        assert len(warnings) == 1
        assert "OSError" in warnings[0].getMessage()
        assert "new_access" not in caplog.text
        assert "new_refresh" not in caplog.text


# ── Sync: Logout ──


class TestAsyncOAuthRefresh:
    """Async: refresh the access token."""

    @pytest.mark.asyncio()
    async def test_refresh_updates_tokens(self) -> None:
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = await authenticated_async_client(raw_client)

        refreshed = {
            "access_token": "refreshed_access",
            "refresh_token": "refreshed_refresh",
            "expires_in": 600,
            "token_type": "Bearer",
        }
        when(raw_client).post(...).thenReturn(
            httpx.Response(200, json=refreshed),
        )

        result = await oauth.refresh_access_token()

        assert result.access_token == "refreshed_access"
        assert oauth.access_token == "refreshed_access"

    @pytest.mark.asyncio()
    async def test_async_refresh_sends_correct_form_data(self) -> None:
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = await authenticated_async_client(raw_client)

        when(raw_client).post(...).thenReturn(
            httpx.Response(200, json=token_json()),
        )
        await oauth.refresh_access_token()

        verify(raw_client).post(
            TOKEN_URL,
            data={
                "grant_type": "refresh_token",
                "refresh_token": "new_refresh",
                "client_id": CLIENT_ID,
                "client_secret": CLIENT_SECRET,
            },
        )

    @pytest.mark.asyncio()
    async def test_refresh_raises_without_stored_token(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = make_async_oauth_client(raw_client)

        with caplog.at_level(logging.WARNING):
            with pytest.raises(AuthenticationError, match="No refresh token"):
                await oauth.refresh_access_token()

        assert "Refresh attempted without refresh token" in caplog.text

    @pytest.mark.asyncio()
    async def test_refresh_raises_on_an_empty_seeded_refresh_token(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = make_async_oauth_client(raw_client)
        oauth.seed_tokens(access_token="a", refresh_token="", expires_in=300)

        with caplog.at_level(logging.WARNING):
            with pytest.raises(AuthenticationError, match="No refresh token available"):
                await oauth.refresh_access_token()

        assert "Refresh attempted without refresh token" in caplog.text
        verify(raw_client, times=0).post(...)

    @pytest.mark.asyncio()
    async def test_refresh_emits_info_on_success(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = await authenticated_async_client(raw_client)
        when(raw_client).post(...).thenReturn(httpx.Response(200, json=token_json()))

        with caplog.at_level(logging.INFO):
            await oauth.refresh_access_token()

        info_records = [r for r in caplog.records if r.levelno == logging.INFO]
        assert len(info_records) == 1
        assert (
            info_records[0].getMessage() == "access token refreshed (expires in 300s)"
        )


# ── Async: Logout ──


class TestAsyncOAuthAutoRefresh:
    """Async: auto-refresh when token is expired."""

    @pytest.mark.asyncio()
    async def test_is_token_expired_true_when_no_token(self) -> None:
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = make_async_oauth_client(raw_client)
        assert oauth.is_token_expired is True

    @pytest.mark.asyncio()
    async def test_get_valid_access_token_returns_token_when_valid(
        self,
    ) -> None:
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(time).monotonic().thenReturn(1000.0)
        oauth = await authenticated_async_client(raw_client)
        assert await oauth.get_valid_access_token() == "new_access"

    @pytest.mark.asyncio()
    async def test_get_valid_access_token_refreshes_when_expired(
        self,
    ) -> None:
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(time).monotonic().thenReturn(1000.0)
        oauth = await authenticated_async_client(raw_client)

        when(time).monotonic().thenReturn(1301.0)
        refreshed = {
            "access_token": "refreshed_access",
            "refresh_token": "refreshed_refresh",
            "expires_in": 600,
            "token_type": "Bearer",
        }
        when(raw_client).post(...).thenReturn(
            httpx.Response(200, json=refreshed),
        )

        result = await oauth.get_valid_access_token()

        assert result == "refreshed_access"

    @pytest.mark.asyncio()
    async def test_get_valid_access_token_raises_when_unauthenticated(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = make_async_oauth_client(raw_client)

        with caplog.at_level(logging.WARNING):
            with pytest.raises(AuthenticationError, match="No refresh token"):
                await oauth.get_valid_access_token()

        assert "Refresh attempted without refresh token" in caplog.text

    @pytest.mark.asyncio()
    async def test_get_valid_access_token_returns_a_seeded_unexpired_token(
        self,
    ) -> None:
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(time).monotonic().thenReturn(1000.0)
        oauth = make_async_oauth_client(raw_client)
        oauth.seed_tokens("seeded_access", "seeded_refresh", 300)

        assert await oauth.get_valid_access_token() == "seeded_access"

    @pytest.mark.asyncio()
    async def test_get_valid_access_token_raises_on_an_empty_seeded_token(
        self,
    ) -> None:
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(time).monotonic().thenReturn(1000.0)
        oauth = make_async_oauth_client(raw_client)
        oauth.seed_tokens("", "seeded_refresh", 300)

        with pytest.raises(AuthenticationError, match="No access token"):
            await oauth.get_valid_access_token()


class TestAsyncOAuthCredentialsHook:
    """Async: the hook is proven on the async client, not inferred from the twin."""

    @pytest.mark.asyncio()
    async def test_implicit_refresh_notifies_the_subscriber(self) -> None:
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(time).monotonic().thenReturn(1000.0)
        oauth = await authenticated_async_client(raw_client)
        rotations: list[tuple[str, str, float]] = []
        oauth.register_credentials_hook(
            lambda access, refresh, expires_in: rotations.append(
                (access, refresh, expires_in),
            ),
        )

        when(time).monotonic().thenReturn(1301.0)
        when(raw_client).post(...).thenReturn(
            httpx.Response(
                200,
                json={
                    "access_token": "refreshed_access",
                    "refresh_token": "refreshed_refresh",
                    "expires_in": 600,
                    "token_type": "Bearer",
                },
            ),
        )
        await oauth.get_valid_access_token()

        assert rotations == [("refreshed_access", "refreshed_refresh", 600)]


# ── Sync: Seed / Snapshot ──
