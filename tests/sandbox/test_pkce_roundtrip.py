"""Sandbox PKCE round-trip and bootstrap _run_from_env tests.

Live round-trip test (TestPkceRoundtrip):
  Exercises the full PKCE flow against the real Keycloak SAND instance:
  build authorize URL → browser auth → exchange code → refresh token →
  persist via FileTokenCache.
  Requires: SB_SANDBOX_CLIENT_ID, SB_SANDBOX_CLIENT_SECRET env vars.
  Marker: sandbox_reachability (opt-in only; excluded from default runs).

Mock-based tests:
- _run_from_env resolves SB_SANDBOX_ENV to the correct sand auth URL
- when SB_SANDBOX_CLIENT_SECRET is set, getpass is never called
"""

from __future__ import annotations

import os
import time
from pathlib import Path

import httpx
import pytest
from mockito import mock, when

import tests.sandbox.bootstrap_token as bootstrap_mod
from smartbroker_plus_sdk import (
    CachedToken,
    FileTokenCache,
    SmartbrokerClient,
    TokenResponse,
)
from smartbroker_plus_sdk import generate_code_challenge, generate_code_verifier
from smartbroker_plus_sdk._auth._oauth import build_authorize_url
from smartbroker_plus_sdk import (
    AuthEndpoints,
    Environment,
    resolve_environment,
)
from smartbroker_plus_sdk._cli._oauth_browser import wait_for_authorization_code

_SAND_AUTH_PREFIX = (
    "https://auth.sand.paas.winning.wocio.de/realms/smartbroker"
    "/protocol/openid-connect/auth?"
)

_COMMON_ENV: dict[str, str] = {
    "SB_SANDBOX_BASE_URL": "https://api.sand.paas.winning.wocio.de",
    "SB_SANDBOX_CLIENT_ID": "test-client",
    "SB_SANDBOX_CLIENT_SECRET": "test-secret",
    "SB_SANDBOX_ENV": "sand",
}

_DEFAULT_REDIRECT_URI = "http://127.0.0.1:8765/callback"

_skip_no_creds = pytest.mark.skipif(
    not os.environ.get("SB_SANDBOX_CLIENT_ID")
    or not os.environ.get("SB_SANDBOX_CLIENT_SECRET"),
    reason="SB_SANDBOX_CLIENT_ID or SB_SANDBOX_CLIENT_SECRET not set",
)


def _fake_token() -> TokenResponse:
    return TokenResponse(
        access_token="acc",
        refresh_token="ref",
        expires_in=3600,
        token_type="Bearer",
    )


class TestRunFromEnvResolvesAuthUrl:
    """_run_from_env passes the correct sand auth URL to wait_for_authorization_code."""

    def test_run_from_env_uses_sand_auth_url(self, tmp_path: Path) -> None:
        captured: list[str] = []

        def capture_auth_url(
            redirect_uri: str,
            state: str,
            auth_url: str,
        ) -> str:
            captured.append(auth_url)
            return "fake-code"

        mock_client = mock(SmartbrokerClient)
        when(bootstrap_mod).wait_for_authorization_code(...).thenAnswer(
            capture_auth_url
        )
        when(bootstrap_mod).SmartbrokerClient(...).thenReturn(mock_client)
        when(mock_client).exchange_authorization_code(...).thenReturn(_fake_token())

        bootstrap_mod._run_from_env(env=dict(_COMMON_ENV), cache_dir=tmp_path)

        assert len(captured) == 1
        assert captured[0].startswith(_SAND_AUTH_PREFIX)


class TestRunFromEnvSecretFromEnv:
    """when SB_SANDBOX_CLIENT_SECRET is in env, getpass is never called."""

    def test_client_secret_in_env_skips_getpass(self, tmp_path: Path) -> None:
        mock_client = mock(SmartbrokerClient)
        when(bootstrap_mod).wait_for_authorization_code(...).thenReturn("fake-code")
        when(bootstrap_mod).SmartbrokerClient(...).thenReturn(mock_client)
        when(mock_client).exchange_authorization_code(...).thenReturn(_fake_token())

        # If getpass were called in a non-TTY environment it would raise an
        # EOFError. Successful completion proves the env-var path was taken.
        bootstrap_mod._run_from_env(env=dict(_COMMON_ENV), cache_dir=tmp_path)


@pytest.mark.sandbox_pkce_roundtrip
@_skip_no_creds
class TestPkceRoundtrip:
    """Live PKCE round-trip against Keycloak SAND.

    Exercises build_authorize_url, generate_code_verifier/challenge,
    wait_for_authorization_code, exchange_authorization_code,
    refresh_access_token, and FileTokenCache persistence.
    """

    def test_full_pkce_roundtrip_persists_refresh_token(self, tmp_path: Path) -> None:
        client_id = os.environ["SB_SANDBOX_CLIENT_ID"]
        client_secret = os.environ["SB_SANDBOX_CLIENT_SECRET"]
        endpoints = resolve_environment(Environment.SAND)
        # Both values point at api.sand…; the fallback is intentionally benign.
        base_url = os.environ.get("SB_SANDBOX_BASE_URL") or endpoints.api_base_url

        code, verifier = _authorize(client_id, endpoints)
        token, refreshed = _exchange_and_refresh(
            base_url, client_id, client_secret, endpoints.token_url, code, verifier
        )
        _assert_persisted(tmp_path, base_url, client_id, token, refreshed)


def _authorize(client_id: str, endpoints: AuthEndpoints) -> tuple[str, str]:
    verifier = generate_code_verifier()
    challenge = generate_code_challenge(verifier)
    state = generate_code_verifier()
    auth_url = build_authorize_url(
        auth_base=endpoints.auth_url,
        client_id=client_id,
        redirect_uri=_DEFAULT_REDIRECT_URI,
        code_challenge=challenge,
        state=state,
    )
    code = wait_for_authorization_code(
        redirect_uri=_DEFAULT_REDIRECT_URI,
        state=state,
        auth_url=auth_url,
    )
    return code, verifier


def _exchange_and_refresh(
    base_url: str,
    client_id: str,
    client_secret: str,
    token_url: str,
    code: str,
    verifier: str,
) -> tuple[TokenResponse, TokenResponse]:
    httpx_client = httpx.Client(base_url=base_url)
    try:
        client = SmartbrokerClient(
            base_url=base_url,
            token_url=token_url,
            client_id=client_id,
            client_secret=client_secret,
            httpx_client=httpx_client,
        )
        token = client.exchange_authorization_code(
            code=code,
            redirect_uri=_DEFAULT_REDIRECT_URI,
            code_verifier=verifier,
        )
        refreshed = client.refresh_access_token()
    finally:
        httpx_client.close()
    return token, refreshed


def _assert_persisted(
    tmp_path: Path,
    base_url: str,
    client_id: str,
    token: TokenResponse,
    refreshed: TokenResponse,
) -> None:
    assert token.access_token
    assert token.refresh_token
    assert refreshed.access_token

    refresh_token = refreshed.refresh_token or token.refresh_token
    cache_key = f"{base_url}|{client_id}"
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    cache = FileTokenCache(cache_dir)
    cache.save(
        cache_key,
        CachedToken(
            access_token=refreshed.access_token,
            refresh_token=refresh_token,
            expires_at=time.time() + refreshed.expires_in,
        ),
    )
    persisted = cache.load(cache_key)
    assert persisted is not None
    assert persisted.access_token == refreshed.access_token
    assert persisted.refresh_token == refresh_token
