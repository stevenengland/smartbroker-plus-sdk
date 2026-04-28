"""Tests for bootstrap _run_from_env — env-resolver and secret-from-env path.

These tests cover:
- AC2: _run_from_env resolves SB_SANDBOX_ENV to the correct sand auth URL
- AC8: when SB_SANDBOX_CLIENT_SECRET is set, getpass is never called
"""

from __future__ import annotations

from pathlib import Path

from mockito import mock, when

import tests.sandbox.bootstrap_token as bootstrap_mod
from smartbroker_plus_sdk import SmartbrokerClient, TokenResponse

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


def _fake_token() -> TokenResponse:
    return TokenResponse(
        access_token="acc",
        refresh_token="ref",
        expires_in=3600,
        token_type="Bearer",
    )


class TestRunFromEnvResolvesAuthUrl:
    """AC2: _run_from_env passes the correct sand auth URL to wait_for_authorization_code."""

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
    """AC8: when SB_SANDBOX_CLIENT_SECRET is in env, getpass is never called."""

    def test_client_secret_in_env_skips_getpass(self, tmp_path: Path) -> None:
        mock_client = mock(SmartbrokerClient)
        when(bootstrap_mod).wait_for_authorization_code(...).thenReturn("fake-code")
        when(bootstrap_mod).SmartbrokerClient(...).thenReturn(mock_client)
        when(mock_client).exchange_authorization_code(...).thenReturn(_fake_token())

        # If getpass were called in a non-TTY environment it would raise an
        # EOFError. Successful completion proves the env-var path was taken.
        bootstrap_mod._run_from_env(env=dict(_COMMON_ENV), cache_dir=tmp_path)
