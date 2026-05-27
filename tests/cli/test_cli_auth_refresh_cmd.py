"""Behavioral tests for the `sbplus auth refresh` command.

Covers the active-credential default path and error handling when no
active credential is set or its cached token is missing. The alias
selector behavior lives in ``test_cli_auth_refresh_alias.py``.
"""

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
from smartbroker_plus_sdk._auth._credential_prefs import (
    CredentialPreferences,
    CredentialPreferencesStore,
)
from smartbroker_plus_sdk._auth._token_cache._cached_token import CachedToken
from smartbroker_plus_sdk._auth._token_cache._file_token_cache import FileTokenCache
from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk._client import SmartbrokerClient
from smartbroker_plus_sdk._models._auth import TokenResponse
from smartbroker_plus_sdk.exceptions import SessionInvalidCause, SessionInvalidError

_BASE_URL = "http://api.example.com"
_CLIENT_ID = "active-client"
_ACTIVE_KEY = f"{_BASE_URL}|{_CLIENT_ID}"
_ALIAS = "example"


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


def _seed_credential(cache_dir: Path, key: str, alias: str | None = _ALIAS) -> None:
    FileTokenCache(cache_dir).save(key, _expired_token())
    CredentialPreferencesStore(cache_dir).save(
        key,
        CredentialPreferences(
            schema_version=1,
            environment=None,
            auth_base_override="http://auth.example.com",
            alias=alias,
        ),
    )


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
    def test_refresh_persists_new_bearer_for_active_credential(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _seed_credential(tmp_path, _ACTIVE_KEY)
        _set_active(tmp_path, _CLIENT_ID)
        _stub_refresh_client()

        result = runner.invoke(app, ["--cache-dir", str(tmp_path), "auth", "refresh"])

        assert result.exit_code == 0
        expected = f"Refreshed {_ALIAS} ({_CLIENT_ID} @ {_BASE_URL})"
        assert expected in result.output
        stored = FileTokenCache(tmp_path).load(_ACTIVE_KEY)
        assert stored is not None
        assert stored.access_token == "new-access"


class TestAuthRefreshExpiredRefreshToken:
    def test_refresh_token_rejection_exits_nonzero_with_login_pointer(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _seed_credential(tmp_path, _ACTIVE_KEY)
        _set_active(tmp_path, _CLIENT_ID)
        _stub_refresh_client(
            SessionInvalidError("invalid_grant", cause=SessionInvalidCause.UNKNOWN)
        )

        result = runner.invoke(app, ["--cache-dir", str(tmp_path), "auth", "refresh"])

        assert result.exit_code != 0
        assert "sbplus auth login" in result.output


class TestAuthRefreshErrors:
    def test_no_active_credential_exits_with_error(
        self, runner: Any, tmp_path: Path
    ) -> None:
        result = runner.invoke(app, ["--cache-dir", str(tmp_path), "auth", "refresh"])

        assert result.exit_code != 0
        assert "auth login" in result.output

    def test_active_credential_without_cached_token_exits_with_error(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _set_active(tmp_path, _CLIENT_ID)

        result = runner.invoke(app, ["--cache-dir", str(tmp_path), "auth", "refresh"])

        assert result.exit_code != 0
        assert "No cached credentials" in result.output
