"""Tests for OAuth2 module: PKCE, OAuthClient, AsyncOAuthClient."""

# Exercises internal OAuth layer; retains internal imports per public-surface exception rule (see issue #45).

import logging
import re
import time
from typing import cast

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_sdk._auth._oauth import AsyncOAuthClient, OAuthClient
from smartbroker_plus_sdk import generate_code_challenge, generate_code_verifier
from smartbroker_plus_sdk.exceptions import (
    AuthenticationError,
    SessionInvalidCause,
    SessionInvalidError,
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
LOGOUT_URL = "https://auth.example.com/realms/test/protocol/openid-connect/logout"

_VERIFIER_PATTERN = re.compile(r"[A-Za-z0-9_-]+")


# ── PKCE ──


class TestPkceCodeVerifier:
    """PKCE code_verifier generation per RFC 7636."""

    def test_verifier_is_url_safe_string(self) -> None:
        verifier = generate_code_verifier()
        assert isinstance(verifier, str)
        assert _VERIFIER_PATTERN.fullmatch(verifier)

    def test_verifier_meets_minimum_length(self) -> None:
        verifier = generate_code_verifier()
        assert len(verifier) >= 43

    def test_verifiers_are_unique(self) -> None:
        verifiers = {generate_code_verifier() for _ in range(10)}
        assert len(verifiers) == 10


class TestPkceCodeChallenge:
    """PKCE S256 code_challenge generation per RFC 7636."""

    def test_known_rfc7636_vector(self) -> None:
        verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
        challenge = generate_code_challenge(verifier)
        assert challenge == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"

    def test_challenge_contains_no_padding(self) -> None:
        challenge = generate_code_challenge("test_verifier_value")
        assert "=" not in challenge

    def test_challenge_is_deterministic(self) -> None:
        verifier = generate_code_verifier()
        first = generate_code_challenge(verifier)
        second = generate_code_challenge(verifier)
        assert first == second


# ── Sync: Exchange ──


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
        ("status_code", "body", "expected_pattern"),
        [
            (400, "not json at all", "HTTP 400"),
            (500, '["unexpected_array"]', "HTTP 500"),
            (401, '{"error": "unauthorized"}', "unauthorized"),
            (
                400,
                '{"error": "bad", "error_description": "details"}',
                "bad: details",
            ),
            (502, "{}", "HTTP 502"),
        ],
        ids=[
            "non-json-body",
            "non-dict-json",
            "error-only",
            "error-with-description",
            "empty-json-object",
        ],
    )
    def test_error_response_parsing(
        self,
        status_code: int,
        body: str,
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
            AuthenticationError,
            match=re.escape(expected_pattern),
        ):
            oauth.exchange_authorization_code("c", "u", "v")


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

    def test_refresh_never_classifies_refresh_jwt_expired_today(self) -> None:
        """REFRESH_JWT_EXPIRED is reserved on the enum but no wire shape
        currently classifies to it. Guards the reserved-but-unwired invariant.
        """
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw_client)

        for description in ("Token expired", "Refresh token expired", "", None):
            body: dict[str, object] = {"error": "invalid_grant"}
            if description is not None:
                body["error_description"] = description
            when(raw_client).post(...).thenReturn(httpx.Response(400, json=body))
            with pytest.raises(SessionInvalidError) as exc_info:
                oauth.refresh_access_token()
            assert exc_info.value.cause != SessionInvalidCause.REFRESH_JWT_EXPIRED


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


# ── Sync: Logout ──


class TestOAuthLogout:
    """Logout revokes tokens and clears internal state."""

    def test_logout_clears_tokens(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw_client)

        when(raw_client).post(...).thenReturn(httpx.Response(204))
        oauth.logout()

        assert oauth.access_token is None
        assert oauth.refresh_token is None

    def test_logout_sends_correct_request(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw_client)

        when(raw_client).post(...).thenReturn(httpx.Response(204))
        oauth.logout()

        verify(raw_client).post(
            LOGOUT_URL,
            headers={"Authorization": "Bearer new_access"},
            data={
                "client_id": CLIENT_ID,
                "refresh_token": "new_refresh",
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

    def test_logout_raises_on_server_error(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw_client)

        when(raw_client).post(...).thenReturn(
            httpx.Response(400, json={"error": "invalid_token"}),
        )

        with pytest.raises(AuthenticationError, match="invalid_token"):
            oauth.logout()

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
            headers={"Authorization": "Bearer new_access"},
            data={
                "client_id": CLIENT_ID,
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
    async def test_logout_raises_on_server_error(self) -> None:
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = await authenticated_async_client(raw_client)

        when(raw_client).post(...).thenReturn(
            httpx.Response(
                400,
                json={"error": "invalid_token"},
            ),
        )

        with pytest.raises(AuthenticationError, match="invalid_token"):
            await oauth.logout()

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
            headers={"Authorization": "Bearer new_access"},
            data={
                "client_id": CLIENT_ID,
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


# ── Sync: Seed / Snapshot ──


class TestOAuthSeedTokens:
    """Sync: seed and snapshot token state."""

    def test_seed_tokens_sets_state(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = make_oauth_client(raw_client)

        when(time).monotonic().thenReturn(1000.0)
        oauth.seed_tokens("my_access", "my_refresh", 300.0)

        assert oauth.access_token == "my_access"
        assert oauth.refresh_token == "my_refresh"
        assert oauth.is_token_expired is False

    def test_seed_tokens_expired(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = make_oauth_client(raw_client)

        when(time).monotonic().thenReturn(1000.0)
        oauth.seed_tokens("my_access", "my_refresh", expires_in=0)

        assert oauth.is_token_expired is True

    def test_snapshot_tokens_returns_seeded_values(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = make_oauth_client(raw_client)

        when(time).monotonic().thenReturn(1000.0)
        oauth.seed_tokens("my_access", "my_refresh", 300.0)

        access, refresh, expires_at = oauth.snapshot_tokens()
        assert access == "my_access"
        assert refresh == "my_refresh"
        assert expires_at == 1000 + 300

    def test_snapshot_tokens_returns_none_when_empty(self) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = make_oauth_client(raw_client)

        access, refresh, expires_at = oauth.snapshot_tokens()
        assert access is None
        assert refresh is None
        assert expires_at is None


# ── Async: Seed / Snapshot ──


class TestAsyncOAuthSeedTokens:
    """Async: seed and snapshot token state."""

    @pytest.mark.asyncio()
    async def test_seed_tokens_sets_state(self) -> None:
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = make_async_oauth_client(raw_client)

        when(time).monotonic().thenReturn(1000.0)
        oauth.seed_tokens("my_access", "my_refresh", 300.0)

        assert oauth.access_token == "my_access"
        assert oauth.refresh_token == "my_refresh"
        assert oauth.is_token_expired is False

    @pytest.mark.asyncio()
    async def test_seed_tokens_expired(self) -> None:
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = make_async_oauth_client(raw_client)

        when(time).monotonic().thenReturn(1000.0)
        oauth.seed_tokens("my_access", "my_refresh", expires_in=0)

        assert oauth.is_token_expired is True

    @pytest.mark.asyncio()
    async def test_snapshot_tokens_returns_seeded_values(self) -> None:
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = make_async_oauth_client(raw_client)

        when(time).monotonic().thenReturn(1000.0)
        oauth.seed_tokens("my_access", "my_refresh", 300.0)

        access, refresh, expires_at = oauth.snapshot_tokens()
        assert access == "my_access"
        assert refresh == "my_refresh"
        assert expires_at == 1000 + 300

    @pytest.mark.asyncio()
    async def test_snapshot_tokens_returns_none_when_empty(self) -> None:
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = make_async_oauth_client(raw_client)

        access, refresh, expires_at = oauth.snapshot_tokens()
        assert access is None
        assert refresh is None
        assert expires_at is None
