"""``sbplus auth refresh [<alias>]`` alias-based selector flow.

Covers acceptance criteria AC1-AC5 of slice #402. Mirrors the structure
of ``test_cli_auth_use_alias.py`` (#401): seed FileTokenCache plus a
CredentialPreferencesStore row, drive the Typer runner end-to-end,
verify format-check-before-lookup ordering, alias resolution, the
removed ``--account`` flag, and the canonical ``display_long`` success
line.
"""

import time
from pathlib import Path
from typing import Any

from mockito import mock, when

import smartbroker_plus_sdk._cli._refresh_bearer as refresh_bearer_mod
from smartbroker_plus_sdk import ActiveCredential
from smartbroker_plus_sdk import ActiveCredentialStore
from smartbroker_plus_sdk._auth._credential_prefs import (
    CredentialPreferences,
    CredentialPreferencesStore,
)
from smartbroker_plus_sdk import CachedToken
from smartbroker_plus_sdk import FileTokenCache
from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk import SmartbrokerClient
from smartbroker_plus_sdk import TokenResponse
from smartbroker_plus_sdk import SessionInvalidCause, SessionInvalidError

_CLIENT_ID = "test-client"
_SAND_URL = "https://api.sand.paas.winning.wocio.de"
_PROD_URL = "https://api.smartbrokerplus.de"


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


def _stub_refresh_client() -> None:
    client = mock(SmartbrokerClient)
    when(client).set_credentials(...).thenReturn(None)
    when(client).refresh_access_token().thenReturn(_token_response())
    when(refresh_bearer_mod).make_cached_client(...).thenReturn(client)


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
    FileTokenCache(tmp_path).save(key, _expired_token())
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


class TestAuthRefreshActiveDefault:
    """AC1 — no positional refreshes the active credential via display_long."""

    def test_no_positional_refreshes_active_with_canonical_line(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _cache_credential(
            tmp_path, base_url=_PROD_URL, alias="prod", environment="prod"
        )
        _set_active(tmp_path, _PROD_URL)
        _stub_refresh_client()

        result = runner.invoke(app, ["--cache-dir", str(tmp_path), "auth", "refresh"])

        assert result.exit_code == 0
        expected = f"Refreshed prod ({_CLIENT_ID} @ {_PROD_URL})"
        assert expected in result.output
        stored = FileTokenCache(tmp_path).load(f"{_PROD_URL}|{_CLIENT_ID}")
        assert stored is not None
        assert stored.access_token == "new-access"


class TestAuthRefreshPositionalAlias:
    """AC2 — positional alias refreshes the named credential regardless of active."""

    def test_positional_prod_refreshes_prod_only(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _cache_credential(
            tmp_path, base_url=_PROD_URL, alias="prod", environment="prod"
        )
        _cache_credential(
            tmp_path, base_url=_SAND_URL, alias="sand", environment="sand"
        )
        # Active is sand — refresh must still target prod.
        _set_active(tmp_path, _SAND_URL)
        _stub_refresh_client()

        result = runner.invoke(
            app, ["--cache-dir", str(tmp_path), "auth", "refresh", "prod"]
        )

        assert result.exit_code == 0
        expected = f"Refreshed prod ({_CLIENT_ID} @ {_PROD_URL})"
        assert expected in result.output
        cache = FileTokenCache(tmp_path)
        refreshed = cache.load(f"{_PROD_URL}|{_CLIENT_ID}")
        assert refreshed is not None
        assert refreshed.access_token == "new-access"
        untouched = cache.load(f"{_SAND_URL}|{_CLIENT_ID}")
        assert untouched is not None
        assert untouched.access_token == "old-access"


class TestAuthRefreshRawKeyRejection:
    """AC3 — selector containing ``|`` is rejected before any store lookup."""

    def test_pipe_selector_exits_1_with_raw_key_message(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _cache_credential(
            tmp_path, base_url=_PROD_URL, alias="prod", environment="prod"
        )
        _set_active(tmp_path, _PROD_URL)

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "refresh", "https://x|client"],
        )

        assert result.exit_code == 1
        combined = " ".join((result.output + result.stderr).split())
        assert "'https://x|client' looks like a raw cache key" in combined
        # Active and stored tokens must be untouched on a format-check rejection.
        assert ActiveCredentialStore(tmp_path).load() == ActiveCredential(
            base_url=_PROD_URL, client_id=_CLIENT_ID
        )
        stored = FileTokenCache(tmp_path).load(f"{_PROD_URL}|{_CLIENT_ID}")
        assert stored is not None
        assert stored.access_token == "old-access"

    def test_format_check_runs_before_prefs_load(
        self, runner: Any, tmp_path: Path
    ) -> None:
        """Raw-key rejection fires without falling through to unknown-alias."""
        _cache_credential(
            tmp_path, base_url=_PROD_URL, alias="prod", environment="prod"
        )
        _set_active(tmp_path, _PROD_URL)

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "refresh", "foo|bar"],
        )

        assert result.exit_code == 1
        assert "looks like a raw cache key" in result.output
        assert "No credential aliased" not in result.output


class TestAuthRefreshUnknownAlias:
    """AC4 — unknown alias surfaces the same wording as ``auth use``."""

    def test_unknown_alias_message_and_exit_1(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _cache_credential(
            tmp_path, base_url=_PROD_URL, alias="prod", environment="prod"
        )
        _set_active(tmp_path, _PROD_URL)

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "refresh", "no-such-alias"],
        )

        assert result.exit_code == 1
        combined = " ".join((result.output + result.stderr).split())
        expected = (
            "No credential aliased 'no-such-alias'. "
            "Run 'sbplus auth list' to see available aliases."
        )
        assert expected in combined


class TestAuthRefreshAccountFlagRemoved:
    """AC5 — legacy ``--account`` flag exits 2 with the deprecation message."""

    def test_account_flag_exits_2_with_deprecation_message(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _cache_credential(
            tmp_path, base_url=_PROD_URL, alias="prod", environment="prod"
        )
        _set_active(tmp_path, _PROD_URL)

        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "auth",
                "refresh",
                "--account",
                "anything",
            ],
        )

        assert result.exit_code == 2
        combined = " ".join((result.output + result.stderr).split())
        expected = (
            "--account is no longer accepted; pass the credential alias "
            "as a positional: 'sbplus auth refresh <alias>'"
        )
        assert expected in combined

    def test_account_flag_does_not_appear_in_help(self, runner: Any) -> None:
        result = runner.invoke(app, ["auth", "refresh", "--help"])
        assert result.exit_code == 0
        assert "--account" not in result.output


class TestAuthRefreshNoCachedTokenErrorUsesDisplayLong:
    """Anti-regression for F2: ``auth refresh`` no-cached-credentials error
    routes through ``display_long(entry)`` rather than an ad-hoc
    ``{client_id} @ {base_url}`` f-string.
    """

    def test_error_line_uses_canonical_credential_shape(
        self, runner: Any, tmp_path: Path
    ) -> None:
        # Seed prefs row WITHOUT a matching token-cache row, then activate.
        key = f"{_PROD_URL}|{_CLIENT_ID}"
        CredentialPreferencesStore(tmp_path).save(
            key,
            CredentialPreferences(
                schema_version=1,
                environment="prod",
                auth_base_override=None,
                alias="prod",
            ),
        )
        _set_active(tmp_path, _PROD_URL)

        result = runner.invoke(app, ["--cache-dir", str(tmp_path), "auth", "refresh"])

        assert result.exit_code == 1
        combined = " ".join((result.output + result.stderr).split())
        canonical = f"prod ({_CLIENT_ID} @ {_PROD_URL})"
        assert canonical in combined
        # Pre-fix the message contained the bare client_id @ base_url form.
        assert f"for {_CLIENT_ID} @ {_PROD_URL}" not in combined


def _stub_ended_session() -> None:
    client = mock(SmartbrokerClient)
    when(client).set_credentials(...).thenReturn(None)
    when(client).refresh_access_token().thenRaise(
        SessionInvalidError(
            "invalid_grant: Session not active",
            cause=SessionInvalidCause.UNKNOWN,
        )
    )
    when(refresh_bearer_mod).make_cached_client(...).thenReturn(client)


class TestEndedSessionNamesTheRefreshedCredential:
    """The recovery steps target the credential that failed, not the active one."""

    def test_names_the_alias_and_its_environment(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _cache_credential(
            tmp_path, base_url=_SAND_URL, alias="sand", environment="sand"
        )
        _cache_credential(
            tmp_path, base_url=_PROD_URL, alias="prod", environment="prod"
        )
        _set_active(tmp_path, _SAND_URL)
        _stub_ended_session()

        result = runner.invoke(
            app, ["--cache-dir", str(tmp_path), "auth", "refresh", "prod"]
        )

        stderr = " ".join(result.stderr.split())
        assert result.exit_code == 11
        assert "Run 'sbplus auth logout prod'" in stderr
        assert "'sbplus auth login --env prod'" in stderr
        assert "'sbplus auth logout'," not in stderr

    def test_names_a_custom_authorization_server(
        self, runner: Any, tmp_path: Path
    ) -> None:
        custom = "https://idp.example.test/realms/custom"
        _cache_credential(
            tmp_path,
            base_url="https://api.example.test",
            alias="custom",
            auth_base_override=custom,
        )
        _set_active(tmp_path, _SAND_URL)
        _stub_ended_session()

        result = runner.invoke(
            app, ["--cache-dir", str(tmp_path), "auth", "refresh", "custom"]
        )

        stderr = " ".join(result.stderr.split())
        assert result.exit_code == 11
        assert "Run 'sbplus auth logout custom'" in stderr
        assert f"'sbplus --auth-base-url {custom} auth login'" in stderr
