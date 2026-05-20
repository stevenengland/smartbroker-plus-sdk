"""Assert that no secrets appear in INFO log records across all four promoted INFO paths."""

import logging
from pathlib import Path
from typing import cast

import httpx
import pytest
from mockito import mock, when

import smartbroker_plus_sdk as sdk

_FAKE_ACCESS_TOKEN = "FAKE_ACCESS_TOKEN_SENTINEL_12345"
_FAKE_REFRESH_TOKEN = "FAKE_REFRESH_TOKEN_SENTINEL_67890"
_FAKE_CLIENT_SECRET = "FAKE_CLIENT_SECRET_SENTINEL_ABCDE"

_TOKEN_URL = "https://auth.example.com/realms/test/protocol/openid-connect/token"
_LOGOUT_URL = "https://auth.example.com/realms/test/protocol/openid-connect/logout"
_CLIENT_ID = "test_client"


def _token_response_json(
    access: str = _FAKE_ACCESS_TOKEN,
    refresh: str = _FAKE_REFRESH_TOKEN,
    expires_in: int = 300,
) -> dict[str, object]:
    return {
        "access_token": access,
        "refresh_token": refresh,
        "expires_in": expires_in,
        "token_type": "Bearer",
    }


def _make_oauth_client(raw_client: httpx.Client) -> sdk.OAuthClient:
    return sdk.OAuthClient(
        client=raw_client,
        token_url=_TOKEN_URL,
        client_id=_CLIENT_ID,
        client_secret=_FAKE_CLIENT_SECRET,
        logout_url=_LOGOUT_URL,
    )


def _authenticated_oauth_client(raw_client: httpx.Client) -> sdk.OAuthClient:
    when(raw_client).post(...).thenReturn(
        httpx.Response(200, json=_token_response_json()),
    )
    client = _make_oauth_client(raw_client)
    client.exchange_authorization_code("code", "https://r.co", "v")
    return client


def _no_secrets_in_info(records: list[logging.LogRecord]) -> None:
    info_messages = [r.getMessage() for r in records if r.levelno == logging.INFO]
    for msg in info_messages:
        assert _FAKE_ACCESS_TOKEN not in msg, f"Bearer token leaked in INFO: {msg!r}"
        assert _FAKE_REFRESH_TOKEN not in msg, f"Refresh token leaked in INFO: {msg!r}"
        assert _FAKE_CLIENT_SECRET not in msg, f"Client secret leaked in INFO: {msg!r}"


class TestRedactionAfterInfoPromotions:
    """No secrets appear in any INFO record across all four promoted paths."""

    def test_exchange_info_contains_no_secrets(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        when(raw_client).post(...).thenReturn(
            httpx.Response(200, json=_token_response_json()),
        )
        oauth = _make_oauth_client(raw_client)

        with caplog.at_level(logging.INFO):
            oauth.exchange_authorization_code(
                code="some_code",
                redirect_uri="https://redirect.example.com",
                code_verifier="verifier123",
            )

        _no_secrets_in_info(caplog.records)

    def test_refresh_info_contains_no_secrets(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = _authenticated_oauth_client(raw_client)
        when(raw_client).post(...).thenReturn(
            httpx.Response(200, json=_token_response_json()),
        )

        with caplog.at_level(logging.INFO):
            oauth.refresh_access_token()

        _no_secrets_in_info(caplog.records)

    def test_logout_info_contains_no_secrets(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        raw_client = cast(httpx.Client, mock(httpx.Client))
        oauth = _authenticated_oauth_client(raw_client)
        when(raw_client).post(...).thenReturn(httpx.Response(204))

        with caplog.at_level(logging.INFO):
            oauth.logout()

        _no_secrets_in_info(caplog.records)

    def test_two_factor_mint_info_contains_no_secrets(
        self, caplog: pytest.LogCaptureFixture, tmp_path: Path
    ) -> None:
        two_factor_client = cast(sdk.TwoFactorClient, mock(sdk.TwoFactorClient))
        cache = sdk.FileTokenCache(tmp_path)
        source = sdk.TwoFactorTokenSource(
            client=two_factor_client,
            cache=cache,
            cache_key="test_profile",
            interactive=True,
        )

        pending_token = sdk.ApprovalRequiredError(
            token=sdk.Token(iat=0, exp=9999999999)
        )
        when(two_factor_client).create_token(...).thenReturn(pending_token)

        with caplog.at_level(logging.INFO):
            with pytest.raises(sdk.TwoFactorError):
                source.get(_FAKE_ACCESS_TOKEN)

        _no_secrets_in_info(caplog.records)
        info_messages = [
            r.getMessage() for r in caplog.records if r.levelno == logging.INFO
        ]
        assert any(
            "2FA" in msg or "approval" in msg for msg in info_messages
        ), "Expected 2FA mint INFO record to be present"
