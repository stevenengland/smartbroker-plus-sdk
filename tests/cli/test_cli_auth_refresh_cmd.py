"""Behavioral tests for the `sbplus auth refresh` command."""

import time
from pathlib import Path
from typing import Any

from mockito import mock, when

import smartbroker_plus_sdk._cli._refresh_bearer as refresh_bearer_mod
from smartbroker_plus_sdk._auth._active_credential._active_credential import (
    ActiveCredential,
)
from smartbroker_plus_sdk._auth._active_credential._active_credential_store import (
    ActiveCredentialStore,
)
from smartbroker_plus_sdk._auth._token_cache._cached_token import CachedToken
from smartbroker_plus_sdk._auth._token_cache._file_token_cache import FileTokenCache
from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk._client import SmartbrokerClient
from smartbroker_plus_sdk._models._auth import TokenResponse
from smartbroker_plus_sdk.exceptions import RefreshTokenExpiredError

_BASE_URL = "http://api.example.com"
_CLIENT_ID = "active-client"
_ACTIVE_KEY = f"{_BASE_URL}|{_CLIENT_ID}"
_OTHER_CLIENT_ID = "other-client"
_OTHER_KEY = f"{_BASE_URL}|{_OTHER_CLIENT_ID}"


def _expired_token() -> CachedToken:
    return CachedToken(
        access_token="old-access",
        refresh_token="old-refresh",
        expires_at=time.time() - 3600,
        client_secret="cli-secret",
    )


def _token_response() -> TokenResponse:
    return TokenResponse(
        access_token="new-access",
        refresh_token="new-refresh",
        expires_in=3600,
        token_type="Bearer",
    )


def _seed_account(cache_dir: Path, key: str) -> None:
    FileTokenCache(cache_dir).save(key, _expired_token())


def _set_active(cache_dir: Path, client_id: str) -> None:
    ActiveCredentialStore(cache_dir).save(
        ActiveCredential(base_url=_BASE_URL, client_id=client_id)
    )


def _stub_refresh_client(raises: Exception | None = None) -> None:
    client = mock(SmartbrokerClient)
    when(client).set_credentials(...).thenReturn(None)
    if raises is None:
        when(client).refresh_access_token().thenReturn(_token_response())
    else:
        when(client).refresh_access_token().thenRaise(raises)
    when(refresh_bearer_mod).make_client_no_auth(...).thenReturn(client)


class TestAuthRefreshActiveCredential:
    def test_refresh_persists_new_bearer_for_active_account(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _seed_account(tmp_path, _ACTIVE_KEY)
        _set_active(tmp_path, _CLIENT_ID)
        _stub_refresh_client()

        result = runner.invoke(app, ["--cache-dir", str(tmp_path), "auth", "refresh"])

        assert result.exit_code == 0
        assert "Refreshed" in result.output
        assert _CLIENT_ID in result.output
        stored = FileTokenCache(tmp_path).load(_ACTIVE_KEY)
        assert stored is not None
        assert stored.access_token == "new-access"


class TestAuthRefreshExpiredRefreshToken:
    def test_refresh_token_rejection_exits_nonzero_with_login_pointer(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _seed_account(tmp_path, _ACTIVE_KEY)
        _set_active(tmp_path, _CLIENT_ID)
        _stub_refresh_client(RefreshTokenExpiredError("invalid_grant"))

        result = runner.invoke(app, ["--cache-dir", str(tmp_path), "auth", "refresh"])

        assert result.exit_code != 0
        assert "sbplus auth login" in result.output


class TestAuthRefreshNamedAccount:
    def test_account_option_refreshes_named_account_only(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _seed_account(tmp_path, _ACTIVE_KEY)
        _seed_account(tmp_path, _OTHER_KEY)
        _set_active(tmp_path, _CLIENT_ID)
        _stub_refresh_client()

        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "auth",
                "refresh",
                "--account",
                _OTHER_KEY,
            ],
        )

        assert result.exit_code == 0
        assert _OTHER_CLIENT_ID in result.output
        cache = FileTokenCache(tmp_path)
        refreshed = cache.load(_OTHER_KEY)
        assert refreshed is not None
        assert refreshed.access_token == "new-access"
        untouched = cache.load(_ACTIVE_KEY)
        assert untouched is not None
        assert untouched.access_token == "old-access"


class TestAuthRefreshErrors:
    def test_no_active_account_exits_with_error(
        self, runner: Any, tmp_path: Path
    ) -> None:
        result = runner.invoke(app, ["--cache-dir", str(tmp_path), "auth", "refresh"])

        assert result.exit_code != 0
        assert "auth login" in result.output

    def test_unknown_account_key_exits_with_error(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _seed_account(tmp_path, _ACTIVE_KEY)

        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "auth",
                "refresh",
                "--account",
                "http://nope|missing",
            ],
        )

        assert result.exit_code != 0
        assert "not found in cache" in result.output

    def test_active_account_without_cached_token_exits_with_error(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _set_active(tmp_path, _CLIENT_ID)

        result = runner.invoke(app, ["--cache-dir", str(tmp_path), "auth", "refresh"])

        assert result.exit_code != 0
        assert "No cached credentials" in result.output
