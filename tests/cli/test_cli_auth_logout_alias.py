"""``sbplus auth logout [<alias>]`` positional selector + ``--all`` mutex.

Drives the Typer runner end-to-end: default farewell via
``display_long``, positional alias logout, positional-vs-active pointer
semantics, ``--all`` full wipe (cache + prefs + active), mutex against
``--all``, and the raw-key + unknown-alias error wording shared with
``auth use`` (#401).
"""

import time
from pathlib import Path
from typing import Any

import pytest

import smartbroker_plus_sdk._cli._auth_cmd as auth_cmd_mod
from mockito import mock, when
from smartbroker_plus_sdk import SmartbrokerClient
from smartbroker_plus_sdk import ActiveCredential
from smartbroker_plus_sdk import ActiveCredentialStore
from smartbroker_plus_sdk._auth._credential_prefs import (
    CredentialPreferences,
    CredentialPreferencesStore,
)
from smartbroker_plus_sdk import CachedToken
from smartbroker_plus_sdk import FileTokenCache
from smartbroker_plus_sdk._cli._app import app

_CLIENT_ID = "test-client"
_PROD_CLIENT = "prod-client"
_SAND_URL = "https://api.sand.paas.winning.wocio.de"
_PROD_URL = "https://api.smartbrokerplus.de"


@pytest.fixture(autouse=True)
def no_server_revoke() -> None:
    """Keep logout's server-side revoke off the network; revoking is tested elsewhere."""
    client = mock(SmartbrokerClient)
    when(client).set_credentials(...).thenReturn(None)
    when(client).logout().thenReturn(None)
    when(auth_cmd_mod).make_client_no_auth(...).thenReturn(client)
    when(auth_cmd_mod).make_cached_client(...).thenReturn(client)


def _fresh_token() -> CachedToken:
    return CachedToken(
        access_token="access",
        refresh_token="refresh",
        expires_at=time.time() + 3600,
    )


def _cache_credential(
    tmp_path: Path,
    *,
    base_url: str,
    client_id: str = _CLIENT_ID,
    alias: str | None = None,
    environment: str | None = None,
    auth_base_override: str | None = None,
) -> str:
    """Seed a token-cache entry plus its prefs row; return the cache key."""
    key = f"{base_url}|{client_id}"
    FileTokenCache(tmp_path).save(key, _fresh_token())
    CredentialPreferencesStore(tmp_path).save(
        key,
        CredentialPreferences(
            schema_version=1,
            environment=environment,
            auth_base_override=auth_base_override,
            alias=alias,
        ),
    )
    return key


def _set_active(tmp_path: Path, base_url: str, client_id: str = _CLIENT_ID) -> None:
    ActiveCredentialStore(tmp_path).save(
        ActiveCredential(base_url=base_url, client_id=client_id)
    )


class TestAuthLogoutActiveDefault:
    """Default farewell uses ``display_long`` and clears the active pointer."""

    def test_default_logs_out_active_via_display_long(
        self, runner: Any, tmp_path: Path
    ) -> None:
        key = _cache_credential(
            tmp_path, base_url=_PROD_URL, alias="prod", environment="prod"
        )
        _set_active(tmp_path, _PROD_URL)

        result = runner.invoke(app, ["--cache-dir", str(tmp_path), "auth", "logout"])

        assert result.exit_code == 0
        expected = f"Logged out prod ({_CLIENT_ID} @ {_PROD_URL})"
        assert expected in result.output
        assert FileTokenCache(tmp_path).load(key) is None
        assert ActiveCredentialStore(tmp_path).load() is None


class TestAuthLogoutPositionalNonActive:
    """Positional alias logs out the named credential; active pointer untouched."""

    def test_positional_non_active_keeps_active(
        self, runner: Any, tmp_path: Path
    ) -> None:
        prod_key = _cache_credential(
            tmp_path,
            base_url=_PROD_URL,
            client_id=_PROD_CLIENT,
            alias="prod",
            environment="prod",
        )
        sand_key = _cache_credential(
            tmp_path, base_url=_SAND_URL, alias="sand", environment="sand"
        )
        _set_active(tmp_path, _SAND_URL)

        result = runner.invoke(
            app, ["--cache-dir", str(tmp_path), "auth", "logout", "prod"]
        )

        assert result.exit_code == 0
        expected = f"Logged out prod ({_PROD_CLIENT} @ {_PROD_URL})"
        assert expected in result.output
        cache = FileTokenCache(tmp_path)
        assert cache.load(prod_key) is None
        assert cache.load(sand_key) is not None
        active = ActiveCredentialStore(tmp_path).load()
        assert active == ActiveCredential(base_url=_SAND_URL, client_id=_CLIENT_ID)


class TestAuthLogoutPositionalActive:
    """Positional alias matching the active credential clears the active pointer."""

    def test_positional_matching_active_clears_active(
        self, runner: Any, tmp_path: Path
    ) -> None:
        prod_key = _cache_credential(
            tmp_path,
            base_url=_PROD_URL,
            client_id=_PROD_CLIENT,
            alias="prod",
            environment="prod",
        )
        sand_key = _cache_credential(
            tmp_path, base_url=_SAND_URL, alias="sand", environment="sand"
        )
        _set_active(tmp_path, _PROD_URL, _PROD_CLIENT)

        result = runner.invoke(
            app, ["--cache-dir", str(tmp_path), "auth", "logout", "prod"]
        )

        assert result.exit_code == 0
        cache = FileTokenCache(tmp_path)
        assert cache.load(prod_key) is None
        assert cache.load(sand_key) is not None
        assert ActiveCredentialStore(tmp_path).load() is None


class TestAuthLogoutAll:
    """``--all`` wipes every cache row, every prefs row, and the active pointer."""

    def test_all_wipes_cache_prefs_active(self, runner: Any, tmp_path: Path) -> None:
        prod_key = _cache_credential(
            tmp_path, base_url=_PROD_URL, alias="prod", environment="prod"
        )
        sand_key = _cache_credential(
            tmp_path, base_url=_SAND_URL, alias="sand", environment="sand"
        )
        _set_active(tmp_path, _PROD_URL)

        result = runner.invoke(
            app, ["--cache-dir", str(tmp_path), "auth", "logout", "--all"]
        )

        assert result.exit_code == 0
        cache = FileTokenCache(tmp_path)
        assert cache.load(prod_key) is None
        assert cache.load(sand_key) is None
        prefs_store = CredentialPreferencesStore(tmp_path)
        assert prefs_store.load(prod_key) is None
        assert prefs_store.load(sand_key) is None
        assert ActiveCredentialStore(tmp_path).load() is None


class TestAuthLogoutMutex:
    """Positional + ``--all`` together → Typer usage error, exit 2."""

    def test_positional_and_all_are_mutually_exclusive(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _cache_credential(
            tmp_path, base_url=_PROD_URL, alias="prod", environment="prod"
        )

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "logout", "prod", "--all"],
        )

        assert result.exit_code == 2
        combined = " ".join((result.output + result.stderr).split())
        assert "mutually exclusive" in combined
        assert "--all" in combined


class TestAuthLogoutUnknownAlias:
    """Unknown alias prints the typed error and exits 1."""

    def test_unknown_alias_message_and_exit_1(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _cache_credential(
            tmp_path, base_url=_PROD_URL, alias="prod", environment="prod"
        )

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "logout", "no-such-alias"],
        )

        assert result.exit_code == 1
        combined = " ".join((result.output + result.stderr).split())
        expected = (
            "No credential aliased 'no-such-alias'. "
            "Run 'sbplus auth list' to see available aliases."
        )
        assert expected in combined


class TestAuthLogoutRawKeyRejection:
    """Selector containing ``|`` is rejected with the raw-key message."""

    def test_pipe_selector_exits_1_with_raw_key_message(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _cache_credential(
            tmp_path, base_url=_PROD_URL, alias="prod", environment="prod"
        )

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "logout", "https://x|client"],
        )

        assert result.exit_code == 1
        combined = " ".join((result.output + result.stderr).split())
        assert "'https://x|client' looks like a raw cache key" in combined
