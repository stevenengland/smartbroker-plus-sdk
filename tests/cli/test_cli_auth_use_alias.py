"""``sbplus auth use <alias>`` alias-based selector flow.

Covers acceptance criteria AC1-AC5 of slice #401. Tests drive the Typer
runner end-to-end and verify the format-check-before-lookup ordering,
the reserved + custom happy paths, and the typed error messages.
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
    """Seed a token cache entry plus its prefs row; return the cache key."""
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


class TestAuthUseReservedHappyPath:
    """AC1 — ``sbplus auth use prod`` activates the prod row, prints display_long."""

    def test_activates_prod_and_prints_canonical_line(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _cache_credential(
            tmp_path, base_url=_PROD_URL, alias="prod", environment="prod"
        )

        result = runner.invoke(
            app, ["--cache-dir", str(tmp_path), "auth", "use", "prod"]
        )

        assert result.exit_code == 0
        expected = f"Activated prod ({_CLIENT_ID} @ {_PROD_URL})"
        assert expected in result.output
        active = ActiveCredentialStore(tmp_path).load()
        assert active == ActiveCredential(base_url=_PROD_URL, client_id=_CLIENT_ID)


class TestAuthUseCustomAliasHappyPath:
    """AC2 — ``sbplus auth use my-fork`` activates the matching custom row."""

    def test_activates_custom_and_prints_canonical_line(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _cache_credential(
            tmp_path,
            base_url=_CUSTOM_API,
            alias="my-fork",
            auth_base_override=_CUSTOM_AUTH,
        )

        result = runner.invoke(
            app, ["--cache-dir", str(tmp_path), "auth", "use", "my-fork"]
        )

        assert result.exit_code == 0
        expected = f"Activated my-fork ({_CLIENT_ID} @ {_CUSTOM_API})"
        assert expected in result.output
        active = ActiveCredentialStore(tmp_path).load()
        assert active == ActiveCredential(base_url=_CUSTOM_API, client_id=_CLIENT_ID)


class TestAuthUseRawKeyRejection:
    """AC3 — selector containing ``|`` is rejected before any store lookup."""

    def test_pipe_selector_exits_1_with_raw_key_message(
        self, runner: Any, tmp_path: Path
    ) -> None:
        # Seed an unrelated credential so the gate passes; the format check
        # must reject *before* any prefs/cache lookup runs.
        _cache_credential(
            tmp_path, base_url=_PROD_URL, alias="prod", environment="prod"
        )

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "use", "https://x|client"],
        )

        assert result.exit_code == 1
        combined = " ".join((result.output + result.stderr).split())
        expected = (
            "'https://x|client' looks like a raw cache key; "
            "auth use accepts a credential alias — see 'sbplus auth list'"
        )
        assert expected in combined

    def test_active_pointer_unchanged_on_raw_key(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _cache_credential(
            tmp_path, base_url=_PROD_URL, alias="prod", environment="prod"
        )

        runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "use", "https://x|client"],
        )

        assert ActiveCredentialStore(tmp_path).load() is None

    def test_format_check_runs_before_prefs_load(
        self, runner: Any, tmp_path: Path
    ) -> None:
        """Raw key rejection happens without touching the prefs store.

        If the format check ran *after* the lookup, a malformed selector
        that happens not to exist in the prefs store would surface as
        "unknown alias" — the old error-order bug. The verbatim message
        carries the raw-key wording, never the unknown-alias wording.
        """
        _cache_credential(
            tmp_path, base_url=_PROD_URL, alias="prod", environment="prod"
        )

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "use", "foo|bar"],
        )

        assert result.exit_code == 1
        assert "looks like a raw cache key" in result.output
        assert "No credential aliased" not in result.output


class TestAuthUseUnknownAlias:
    """AC4 — unknown alias prints the typed error and exits 1."""

    def test_unknown_alias_message_and_exit_1(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _cache_credential(
            tmp_path, base_url=_PROD_URL, alias="prod", environment="prod"
        )

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "use", "no-such-alias"],
        )

        assert result.exit_code == 1
        combined = " ".join((result.output + result.stderr).split())
        expected = (
            "No credential aliased 'no-such-alias'. "
            "Run 'sbplus auth list' to see available aliases."
        )
        assert expected in combined
        # Active pointer not flipped by a failed lookup.
        assert ActiveCredentialStore(tmp_path).load() is None


class TestAuthUseReservedWithoutCache:
    """AC5 — reserved alias with no matching cached row reports canonical URL."""

    def test_sand_without_cache_message_and_exit_1(
        self, runner: Any, tmp_path: Path
    ) -> None:
        # Seed prod so the gate passes; resolver must still reject sand.
        _cache_credential(
            tmp_path, base_url=_PROD_URL, alias="prod", environment="prod"
        )

        result = runner.invoke(
            app, ["--cache-dir", str(tmp_path), "auth", "use", "sand"]
        )

        assert result.exit_code == 1
        combined = " ".join((result.output + result.stderr).split())
        expected = (
            f"Reserved alias 'sand' resolves to {_SAND_URL} "
            "but no matching credential is cached. "
            "Run 'sbplus auth login --env sand' first."
        )
        assert expected in combined
        assert ActiveCredentialStore(tmp_path).load() is None


class TestAuthUseHelp:
    """AC7 (structural) — help text reads ``<alias>`` not ``account key``."""

    def test_help_mentions_alias_not_account_key(self, runner: Any) -> None:
        result = runner.invoke(app, ["auth", "use", "--help"])
        assert result.exit_code == 0
        assert "alias" in result.output.lower()
        assert "account key" not in result.output.lower()
