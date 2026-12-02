"""Tests for the OAuth authorization-code exchange and the authorize URL."""

import logging
import re
import secrets
from typing import cast
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_sdk import build_authorize_url, resolve_custom_environment
from smartbroker_plus_sdk.exceptions import (
    AuthenticationError,
    AuthorizationCodeRejectedError,
    ServerError,
    SessionInvalidError,
    SmartbrokerApiError,
)
from .conftest import (
    CLIENT_ID,
    CLIENT_SECRET,
    TOKEN_URL,
    make_async_oauth_client,
    make_oauth_client,
    mock_async_client,
    token_json,
)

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
