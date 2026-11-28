"""Tests for the OAuth token endpoint: exchange, refresh, and error translation."""

import logging
import re
import secrets
import time
from collections.abc import Callable
from typing import Any, cast
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_sdk import build_authorize_url, resolve_custom_environment
from smartbroker_plus_sdk.exceptions import (
    AuthenticationError,
    AuthorizationCodeRejectedError,
    ServerError,
    SessionInvalidCause,
    SessionInvalidError,
    SmartbrokerApiError,
)
from .conftest import (
    authenticated_async_client,
    authenticated_sync_client,
    make_async_oauth_client,
    make_oauth_client,
    mock_async_client,
    token_json,
)

TOKEN_URL = "https://auth.example.com/realms/test/protocol/openid-connect/token"
CLIENT_ID = "test_client"
CLIENT_SECRET = "test_secret"
AUTH_BASE = "https://auth.example.com/realms/test"
AUTH_ENDPOINTS = resolve_custom_environment(AUTH_BASE)


class TestOAuthExchangeAuthorizationCode:
    """Exchange authorization code for tokens."""

    def test_returns_token_response(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        response = httpx.Response(200, json=token_json())
        when(raw_client).post(...).thenReturn(response)

        oauth = make_oauth_client(raw_client)
        result = oauth.exchange_authorization_code(
            code="auth_code",
            redirect_uri="https://redirect.example.com",
            code_verifier="verifier123",
        )

        assert result.access_token == "new_access"
        assert result.refresh_token == "new_refresh"
        assert result.expires_in == 300

    def test_stores_tokens_in_memory(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        response = httpx.Response(200, json=token_json())
        when(raw_client).post(...).thenReturn(response)

        oauth = make_oauth_client(raw_client)
        oauth.exchange_authorization_code(
            code="auth_code",
            redirect_uri="https://redirect.example.com",
            code_verifier="verifier123",
        )

        assert oauth.access_token == "new_access"
        assert oauth.refresh_token == "new_refresh"

    def test_sends_correct_form_data(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        response = httpx.Response(200, json=token_json())
        when(raw_client).post(...).thenReturn(response)

        oauth = make_oauth_client(raw_client)
        oauth.exchange_authorization_code(
            code="auth_code",
            redirect_uri="https://redirect.example.com",
            code_verifier="verifier123",
        )

        verify(raw_client).post(
            TOKEN_URL,
            data={
                "grant_type": "authorization_code",
                "code": "auth_code",
                "redirect_uri": "https://redirect.example.com",
                "client_id": CLIENT_ID,
                "client_secret": CLIENT_SECRET,
                "code_verifier": "verifier123",
            },
        )

    def test_raises_authentication_error_on_failure(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        error_json = {
            "error": "invalid_grant",
            "error_description": "Code not valid",
        }
        response = httpx.Response(400, json=error_json)
        when(raw_client).post(...).thenReturn(response)

        oauth = make_oauth_client(raw_client)
        with pytest.raises(AuthenticationError, match="invalid_grant"):
            oauth.exchange_authorization_code(
                code="bad_code",
                redirect_uri="https://redirect.example.com",
                code_verifier="verifier123",
            )

    def test_a_refused_code_raises_the_rejection_error_with_the_servers_words(
        self,
    ) -> None:
        # Given an authorization server that refuses the code
        raw_client = cast(httpx.Client, mock(httpx.Client))
        error_json = {
            "error": "invalid_grant",
            "error_description": "Incorrect redirect_uri",
        }
        when(raw_client).post(...).thenReturn(httpx.Response(400, json=error_json))
        oauth = make_oauth_client(raw_client)

        # When the code is exchanged
        with pytest.raises(AuthorizationCodeRejectedError) as exc_info:
            oauth.exchange_authorization_code(
                code="the_code",
                redirect_uri="https://redirect.example.com",
                code_verifier="verifier123",
            )

        # Then the server's error pair is carried verbatim
        assert str(exc_info.value) == "invalid_grant: Incorrect redirect_uri"

    def test_a_refused_code_is_not_reported_as_an_invalid_session(self) -> None:
        # Given an authorization server that refuses the code
        raw_client = cast(httpx.Client, mock(httpx.Client))
        error_json = {"error": "invalid_grant", "error_description": "Code not valid"}
        when(raw_client).post(...).thenReturn(httpx.Response(400, json=error_json))
        oauth = make_oauth_client(raw_client)

        # When the code is exchanged
        with pytest.raises(AuthorizationCodeRejectedError) as exc_info:
            oauth.exchange_authorization_code(
                code="bad_code",
                redirect_uri="https://redirect.example.com",
                code_verifier="verifier123",
            )

        # Then the session-invalid error is not what surfaced
        assert not isinstance(exc_info.value, SessionInvalidError)

    def test_tokens_are_none_before_exchange(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = make_oauth_client(raw_client)
        assert oauth.access_token is None
        assert oauth.refresh_token is None

    def test_exchange_emits_info_on_success(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        when(raw_client).post(...).thenReturn(httpx.Response(200, json=token_json()))

        oauth = make_oauth_client(raw_client)
        with caplog.at_level(logging.INFO):
            oauth.exchange_authorization_code(
                code="auth_code",
                redirect_uri="https://redirect.example.com",
                code_verifier="verifier123",
            )

        info_records = [r for r in caplog.records if r.levelno == logging.INFO]
        assert len(info_records) == 1
        assert info_records[0].getMessage() == "OAuth code exchanged, session active"


# ── Sync: Error edge cases ──


class TestOAuthErrorEdgeCases:
    """Edge cases for OAuth error response parsing."""

    @pytest.mark.parametrize(
        ("status_code", "body", "expected", "expected_pattern"),
        [
            (400, "not json at all", AuthenticationError, "HTTP 400"),
            (401, '{"error": "unauthorized"}', AuthenticationError, "unauthorized"),
            (
                400,
                '{"error": "bad", "error_description": "details"}',
                AuthenticationError,
                "bad: details",
            ),
            (500, '["unexpected_array"]', ServerError, "HTTP 500"),
            (502, "{}", ServerError, "HTTP 502"),
        ],
        ids=[
            "non-json-body",
            "error-only",
            "error-with-description",
            "non-dict-json",
            "empty-json-object",
        ],
    )
    def test_error_response_parsing(
        self,
        status_code: int,
        body: str,
        expected: type[SmartbrokerApiError],
        expected_pattern: str,
    ) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        response = httpx.Response(
            status_code,
            content=body.encode(),
            headers={"content-type": "application/json"},
        )
        when(raw_client).post(...).thenReturn(response)

        oauth = make_oauth_client(raw_client)
        with pytest.raises(
            SmartbrokerApiError, match=re.escape(expected_pattern)
        ) as caught:
            oauth.exchange_authorization_code("c", "u", "v")

        assert caught.value.__class__ is expected


# ── Sync: Refresh ──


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


class TestAsyncOAuthExchange:
    """Async: exchange authorization code for tokens."""

    @pytest.mark.asyncio()
    async def test_exchange_returns_tokens(self) -> None:
        raw_client = mock_async_client(httpx.Response(200, json=token_json()))
        oauth = make_async_oauth_client(raw_client)

        result = await oauth.exchange_authorization_code(
            code="auth_code",
            redirect_uri="https://redirect.example.com",
            code_verifier="verifier123",
        )

        assert result.access_token == "new_access"
        assert oauth.access_token == "new_access"
        assert oauth.refresh_token == "new_refresh"

    @pytest.mark.asyncio()
    async def test_exchange_sends_correct_form_data(self) -> None:
        raw_client = mock_async_client(httpx.Response(200, json=token_json()))
        oauth = make_async_oauth_client(raw_client)

        await oauth.exchange_authorization_code(
            code="auth_code",
            redirect_uri="https://redirect.example.com",
            code_verifier="verifier123",
        )

        verify(raw_client).post(
            TOKEN_URL,
            data={
                "grant_type": "authorization_code",
                "code": "auth_code",
                "redirect_uri": "https://redirect.example.com",
                "client_id": CLIENT_ID,
                "client_secret": CLIENT_SECRET,
                "code_verifier": "verifier123",
            },
        )

    @pytest.mark.asyncio()
    async def test_exchange_raises_on_failure(self) -> None:
        error_json = {
            "error": "invalid_grant",
            "error_description": "Bad code",
        }
        raw_client = mock_async_client(httpx.Response(400, json=error_json))
        oauth = make_async_oauth_client(raw_client)

        with pytest.raises(AuthenticationError, match="invalid_grant"):
            await oauth.exchange_authorization_code("bad", "u", "v")

    @pytest.mark.asyncio()
    async def test_exchange_emits_info_on_success(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw_client = mock_async_client(httpx.Response(200, json=token_json()))
        oauth = make_async_oauth_client(raw_client)

        with caplog.at_level(logging.INFO):
            await oauth.exchange_authorization_code(
                code="auth_code",
                redirect_uri="https://redirect.example.com",
                code_verifier="verifier123",
            )

        info_records = [r for r in caplog.records if r.levelno == logging.INFO]
        assert len(info_records) == 1
        assert info_records[0].getMessage() == "OAuth code exchanged, session active"


# ── Async: Refresh ──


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


class TestBuildAuthorizeUrl:
    """Query-component encoding of the authorize URL."""

    def test_reserved_characters_in_values_do_not_become_query_structure(
        self,
    ) -> None:
        url = build_authorize_url(
            AUTH_ENDPOINTS,
            client_id="test_client",
            redirect_uri="https://app.example.com/cb?tenant=acme&next=/home",
            code_challenge="E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM",  # pragma: allowlist secret
            state="a&b c",
        )

        parts = urlsplit(url)
        query = parse_qs(parts.query, strict_parsing=True)

        assert parts.path.endswith("/protocol/openid-connect/auth")
        assert set(query) == {
            "response_type",
            "client_id",
            "redirect_uri",
            "code_challenge",
            "code_challenge_method",
            "state",
            "scope",
        }
        assert query["redirect_uri"] == [
            "https://app.example.com/cb?tenant=acme&next=/home"
        ]
        assert query["state"] == ["a&b c"]
        # parse_qs reads "+" and "%20" back as the same space, so the
        # form-urlencoded spelling the authorization server expects has to be
        # pinned on the raw query.
        assert "state=a%26b+c" in parts.query

    def test_url_safe_inputs_are_emitted_unchanged(self) -> None:
        client_id = "sbplus-cli"
        redirect_uri = "http://127.0.0.1:8765/callback"
        code_challenge = (
            "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"  # pragma: allowlist secret
        )
        state = secrets.token_urlsafe(32)

        url = build_authorize_url(
            AUTH_ENDPOINTS,
            client_id=client_id,
            redirect_uri=redirect_uri,
            code_challenge=code_challenge,
            state=state,
        )

        assert url == (
            f"{AUTH_BASE}/protocol/openid-connect/auth"
            f"?response_type=code"
            f"&client_id={client_id}"
            f"&redirect_uri={redirect_uri}"
            f"&code_challenge={code_challenge}"
            f"&code_challenge_method=S256"
            f"&state={state}"
            f"&scope=openid"
        )


# A token-endpoint call, applied to either client flavour: the sync call
# returns its result and the async one an awaitable, so one table drives both.
_EndpointCall = Callable[[Any], Any]


def _exchange(oauth: Any) -> Any:
    return oauth.exchange_authorization_code("code", "https://r.co", "v")


def _refresh(oauth: Any) -> Any:
    return oauth.refresh_access_token()


def _logout(oauth: Any) -> Any:
    return oauth.logout()


_ENDPOINT_ERROR_CASES = [
    pytest.param(
        _exchange,
        400,
        {"error": "invalid_grant", "error_description": "Code not valid"},
        AuthorizationCodeRejectedError,
        id="refused-code",
    ),
    pytest.param(
        _refresh,
        400,
        {"error": "invalid_grant", "error_description": "Session not active"},
        SessionInvalidError,
        id="dead-session",
    ),
    pytest.param(
        _exchange,
        401,
        {"error": "unauthorized_client"},
        AuthenticationError,
        id="other-token-error",
    ),
    pytest.param(
        _logout,
        400,
        {"error": "invalid_request"},
        AuthenticationError,
        id="failed-logout",
    ),
    pytest.param(
        _refresh,
        503,
        {"error": "temporarily_unavailable"},
        ServerError,
        id="token-endpoint-5xx",
    ),
    pytest.param(
        _exchange,
        500,
        {"error": "server_error"},
        ServerError,
        id="exchange-5xx",
    ),
    pytest.param(
        _logout,
        502,
        {"error": "bad_gateway"},
        ServerError,
        id="logout-5xx",
    ),
    pytest.param(
        _refresh,
        429,
        {"error": "slow_down"},
        AuthenticationError,
        id="too-many-requests-stays-authentication",
    ),
    pytest.param(
        _refresh,
        408,
        {"error": "request_timeout"},
        AuthenticationError,
        id="request-timeout-stays-authentication",
    ),
    pytest.param(
        _refresh,
        503,
        {"error": "invalid_grant", "error_description": "Session not active"},
        SessionInvalidError,
        id="dead-session-under-5xx",
    ),
    pytest.param(
        _exchange,
        500,
        {"error": "invalid_grant", "error_description": "Code not valid"},
        AuthorizationCodeRejectedError,
        id="refused-code-under-5xx",
    ),
]


class TestTokenEndpointErrorCarriesTheStatus:
    """Every member the OAuth mapping returns says which status arrived.

    A ``5xx`` is a ``ServerError``, ``invalid_grant`` keeps its
    grant-specific member whatever the status, and any other error
    stays an ``AuthenticationError``.
    """

    @pytest.mark.parametrize(
        ("call", "status", "body", "expected"), _ENDPOINT_ERROR_CASES
    )
    def test_error_response_carries_the_endpoint_status(
        self,
        call: _EndpointCall,
        status: int,
        body: dict[str, str],
        expected: type[SmartbrokerApiError],
    ) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw)
        when(raw).post(...).thenReturn(httpx.Response(status, json=body))

        with pytest.raises(SmartbrokerApiError) as caught:
            call(oauth)

        assert caught.value.__class__ is expected
        assert caught.value.status_code == status

    @pytest.mark.asyncio()
    @pytest.mark.parametrize(
        ("call", "status", "body", "expected"), _ENDPOINT_ERROR_CASES
    )
    async def test_async_error_response_carries_the_endpoint_status(
        self,
        call: _EndpointCall,
        status: int,
        body: dict[str, str],
        expected: type[SmartbrokerApiError],
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = await authenticated_async_client(raw)
        when(raw).post(...).thenReturn(httpx.Response(status, json=body))

        with pytest.raises(SmartbrokerApiError) as caught:
            await call(oauth)

        assert caught.value.__class__ is expected
        assert caught.value.status_code == status

    def test_a_dead_session_exposes_the_status_beside_its_cause(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw)
        dead_session = {
            "error": "invalid_grant",
            "error_description": "Session not active",
        }
        when(raw).post(...).thenReturn(httpx.Response(400, json=dead_session))

        with pytest.raises(SessionInvalidError) as caught:
            oauth.refresh_access_token()

        assert caught.value.status_code == 400
        assert caught.value.cause is SessionInvalidCause.SERVER_SESSION_REVOKED


_SERVER_FAULTS = [
    pytest.param(
        503,
        b"<html><body>Down for maintenance</body></html>",
        {"content-type": "text/html"},
        id="html-maintenance-page",
    ),
    pytest.param(502, b"", {}, id="no-body"),
]


class TestTokenEndpointServerFault:
    """A token-endpoint 5xx is a server fault, not a refused credential.

    Every other endpoint raises ``ServerError`` for a ``5xx``; the token
    endpoint does too, so a caller can tell an outage from a dead
    session by class.
    """

    @pytest.mark.parametrize(("status", "content", "headers"), _SERVER_FAULTS)
    def test_refresh_server_fault_is_a_server_error(
        self, status: int, content: bytes, headers: dict[str, str]
    ) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw)
        when(raw).post(...).thenReturn(
            httpx.Response(status, content=content, headers=headers)
        )

        with pytest.raises(ServerError) as caught:
            oauth.refresh_access_token()

        assert caught.value.status_code == status
        assert str(caught.value) == f"HTTP {status}"

    @pytest.mark.asyncio()
    @pytest.mark.parametrize(("status", "content", "headers"), _SERVER_FAULTS)
    async def test_async_refresh_server_fault_is_a_server_error(
        self, status: int, content: bytes, headers: dict[str, str]
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = await authenticated_async_client(raw)
        when(raw).post(...).thenReturn(
            httpx.Response(status, content=content, headers=headers)
        )

        with pytest.raises(ServerError) as caught:
            await oauth.refresh_access_token()

        assert caught.value.status_code == status
        assert str(caught.value) == f"HTTP {status}"

    def test_server_fault_keeps_the_oauth_message(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw)
        when(raw).post(...).thenReturn(
            httpx.Response(
                503,
                json={
                    "error": "temporarily_unavailable",
                    "error_description": "maintenance",
                },
            )
        )

        with pytest.raises(ServerError) as caught:
            oauth.refresh_access_token()

        assert str(caught.value) == "temporarily_unavailable: maintenance"
        assert caught.value.status_code == 503


_SESSION_NOT_ACTIVE = {
    "error": "invalid_grant",
    "error_description": "Session not active",
}


class TestSessionInvalidCarriesTheServerWords:
    """The server's ``error: description`` travels apart from our recovery clause."""

    def test_sync_refresh_rejection_carries_the_server_message(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw)
        when(raw).post(...).thenReturn(httpx.Response(400, json=_SESSION_NOT_ACTIVE))

        with pytest.raises(SessionInvalidError) as caught:
            oauth.refresh_access_token()

        assert caught.value.server_message == "invalid_grant: Session not active"

    @pytest.mark.asyncio()
    async def test_async_refresh_rejection_carries_the_server_message(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = await authenticated_async_client(raw)
        when(raw).post(...).thenReturn(httpx.Response(400, json=_SESSION_NOT_ACTIVE))

        with pytest.raises(SessionInvalidError) as caught:
            await oauth.refresh_access_token()

        assert caught.value.server_message == "invalid_grant: Session not active"

    def test_a_directly_raised_error_has_no_server_message(self) -> None:
        error = SessionInvalidError("gone", cause=SessionInvalidCause.UNKNOWN)

        assert error.server_message is None
