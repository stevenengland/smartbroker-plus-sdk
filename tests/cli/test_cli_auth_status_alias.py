"""``sbplus auth status [<alias>]`` selector + pinned output shape.

Covers acceptance criteria of slice #403. Drives the Typer runner end-
to-end: block view header via ``display_long``, ``--all`` table cells
via ``display_label``, positional alias for read-only inspection of a
non-active credential, mutex against ``--all``, raw-key + unknown-alias
error wording shared with ``auth use`` (#401), and the unchanged
empty-state path.
"""

import time
from pathlib import Path
from typing import Any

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

_CLIENT_ID = "test-client"
_PROD_CLIENT = "prod-client"
_SAND_URL = "https://api.sand.paas.winning.wocio.de"
_PROD_URL = "https://api.prod.paas.winning.wocio.de"
_CUSTOM_API = "https://api.example.com"
_CUSTOM_AUTH = "https://auth.example.com"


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


class TestAuthStatusActiveBlockView:
    """Active block view header rendered via ``display_long``."""

    def test_header_uses_display_long_with_status_lines(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _cache_credential(
            tmp_path, base_url=_PROD_URL, alias="prod", environment="prod"
        )
        _set_active(tmp_path, _PROD_URL)

        result = runner.invoke(app, ["--cache-dir", str(tmp_path), "auth", "status"])

        assert result.exit_code == 0
        expected_header = f"prod ({_CLIENT_ID} @ {_PROD_URL})"
        assert expected_header in result.output
        assert "Status:" in result.output
        assert "Expires:" in result.output
        assert "Refresh token:" in result.output


class TestAuthStatusEmptyState:
    """No active credential preserves today's NOT_LOGGED_IN line."""

    def test_no_active_prints_not_logged_in(self, runner: Any, tmp_path: Path) -> None:
        result = runner.invoke(app, ["--cache-dir", str(tmp_path), "auth", "status"])

        assert result.exit_code == 0
        assert "NOT_LOGGED_IN" in result.output


class TestAuthStatusPositionalAlias:
    """Positional alias renders the named credential's block view, no active mutation."""

    def test_positional_prints_block_for_named_credential(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _cache_credential(
            tmp_path,
            base_url=_PROD_URL,
            client_id=_PROD_CLIENT,
            alias="prod",
            environment="prod",
        )
        _cache_credential(
            tmp_path, base_url=_SAND_URL, alias="sand", environment="sand"
        )
        _set_active(tmp_path, _SAND_URL)

        result = runner.invoke(
            app, ["--cache-dir", str(tmp_path), "auth", "status", "prod"]
        )

        assert result.exit_code == 0
        expected_header = f"prod ({_PROD_CLIENT} @ {_PROD_URL})"
        assert expected_header in result.output
        assert "Status:" in result.output

    def test_positional_does_not_change_active_pointer(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _cache_credential(
            tmp_path,
            base_url=_PROD_URL,
            client_id=_PROD_CLIENT,
            alias="prod",
            environment="prod",
        )
        _cache_credential(
            tmp_path, base_url=_SAND_URL, alias="sand", environment="sand"
        )
        _set_active(tmp_path, _SAND_URL)

        runner.invoke(app, ["--cache-dir", str(tmp_path), "auth", "status", "prod"])

        active = ActiveCredentialStore(tmp_path).load()
        assert active == ActiveCredential(base_url=_SAND_URL, client_id=_CLIENT_ID)


class TestAuthStatusAllTable:
    """``--all`` renders a table whose first column is ``Credential`` and uses display_label."""

    def test_table_header_is_credential_and_cells_use_display_label(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _cache_credential(
            tmp_path, base_url=_PROD_URL, alias="prod", environment="prod"
        )
        _cache_credential(
            tmp_path,
            base_url=_CUSTOM_API,
            alias="my-fork",
            auth_base_override=_CUSTOM_AUTH,
        )

        result = runner.invoke(
            app, ["--cache-dir", str(tmp_path), "auth", "status", "--all"]
        )

        assert result.exit_code == 0
        assert "Credential" in result.output
        assert "prod" in result.output
        assert "my-fork" in result.output
        # display_label short form — no raw cache key in cells when alias resolves.
        assert f"{_PROD_URL}|{_CLIENT_ID}" not in result.output
        assert f"{_CUSTOM_API}|{_CLIENT_ID}" not in result.output


class TestAuthStatusMutex:
    """Positional + ``--all`` together → Typer usage error, exit 2."""

    def test_positional_and_all_are_mutually_exclusive(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _cache_credential(
            tmp_path, base_url=_PROD_URL, alias="prod", environment="prod"
        )

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "status", "prod", "--all"],
        )

        assert result.exit_code == 2
        combined = " ".join((result.output + result.stderr).split())
        assert "mutually exclusive" in combined
        assert "--all" in combined


class TestAuthStatusUnknownAlias:
    """Unknown alias prints the typed error and exits 1."""

    def test_unknown_alias_message_and_exit_1(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _cache_credential(
            tmp_path, base_url=_PROD_URL, alias="prod", environment="prod"
        )

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "status", "no-such-alias"],
        )

        assert result.exit_code == 1
        combined = " ".join((result.output + result.stderr).split())
        expected = (
            "No credential aliased 'no-such-alias'. "
            "Run 'sbplus auth list' to see available aliases."
        )
        assert expected in combined


class TestAuthStatusRawKeyRejection:
    """Selector containing ``|`` is rejected with the raw-key message."""

    def test_pipe_selector_exits_1_with_raw_key_message(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _cache_credential(
            tmp_path, base_url=_PROD_URL, alias="prod", environment="prod"
        )

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "status", "https://x|client"],
        )

        assert result.exit_code == 1
        combined = " ".join((result.output + result.stderr).split())
        assert "'https://x|client' looks like a raw cache key" in combined
