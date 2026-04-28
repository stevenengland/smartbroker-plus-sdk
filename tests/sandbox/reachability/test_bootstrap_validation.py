"""Unit tests for bootstrap_token validation functions and bootstrap flow.

Tests run without any real network call — mockito stubs on
wait_for_authorization_code and SmartbrokerClient.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from mockito import mock, when

import tests.sandbox.bootstrap_token as bootstrap_mod
from smartbroker_plus_sdk import (
    CachedToken,
    FileTokenCache,
    SmartbrokerClient,
    TokenResponse,
)
from tests.sandbox.bootstrap_token import check_sand_guard, validate_env_vars


class TestValidateEnvVars:
    def test_raises_when_client_id_missing(self) -> None:
        env = {"SB_SANDBOX_CLIENT_SECRET": "secret"}
        with pytest.raises(SystemExit, match="SB_SANDBOX_CLIENT_ID"):
            validate_env_vars(env)

    def test_raises_when_client_secret_missing(self) -> None:
        env = {"SB_SANDBOX_CLIENT_ID": "client-id"}
        with pytest.raises(SystemExit, match="SB_SANDBOX_CLIENT_SECRET"):
            validate_env_vars(env)

    def test_raises_when_both_missing(self) -> None:
        with pytest.raises(SystemExit):
            validate_env_vars({})

    def test_passes_when_both_present(self) -> None:
        env = {
            "SB_SANDBOX_CLIENT_ID": "client-id",
            "SB_SANDBOX_CLIENT_SECRET": "secret",
        }
        validate_env_vars(env)  # should not raise


class TestCheckSandGuard:
    def test_raises_when_sand_not_in_url(self) -> None:
        with pytest.raises(SystemExit, match=r"\.sand\."):
            check_sand_guard("https://api.example.com")

    def test_passes_when_sand_in_url(self) -> None:
        check_sand_guard("https://api.sand.example.com")  # should not raise

    def test_raises_for_empty_url(self) -> None:
        with pytest.raises(SystemExit):
            check_sand_guard("")


_BASE_URL = "https://api.sand.example.com"
_CLIENT_ID = "sandbox-client"
_CLIENT_SECRET = "sandbox-secret"
_CACHE_KEY = f"{_BASE_URL}|{_CLIENT_ID}"


class TestBootstrapFunction:
    def _fake_token(
        self,
        access_token: str = "access_abc",
        refresh_token: str = "refresh_xyz",
    ) -> TokenResponse:
        return TokenResponse(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_in=3600,
            token_type="Bearer",
        )

    def _run_bootstrap(self, cache_dir: Path, token: TokenResponse) -> None:
        mock_client = mock(SmartbrokerClient)
        when(bootstrap_mod).wait_for_authorization_code(...).thenReturn("fake-code")
        when(bootstrap_mod).SmartbrokerClient(...).thenReturn(mock_client)
        when(mock_client).exchange_authorization_code(...).thenReturn(token)
        bootstrap_mod.bootstrap(
            base_url=_BASE_URL,
            client_id=_CLIENT_ID,
            client_secret=_CLIENT_SECRET,
            auth_base_url=_BASE_URL,
            redirect_uri="http://127.0.0.1:8765/callback",
            cache_dir=cache_dir,
        )

    def test_bootstrap_persists_token_to_cache(self, tmp_path: Path) -> None:
        token = self._fake_token()
        self._run_bootstrap(tmp_path, token)

        cache = FileTokenCache(tmp_path)
        cached = cache.load(_CACHE_KEY)
        assert cached is not None
        assert cached.access_token == "access_abc"
        assert cached.refresh_token == "refresh_xyz"

    def test_bootstrap_overwrites_existing_token(self, tmp_path: Path) -> None:
        first = CachedToken(
            access_token="old_access",
            refresh_token="old_refresh",
            expires_at=time.time() + 3600,
        )
        FileTokenCache(tmp_path).save(_CACHE_KEY, first)

        self._run_bootstrap(tmp_path, self._fake_token("new_access", "new_refresh"))

        cached = FileTokenCache(tmp_path).load(_CACHE_KEY)
        assert cached is not None
        assert cached.access_token == "new_access"
        assert cached.refresh_token == "new_refresh"
