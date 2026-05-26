"""``sbplus auth login`` always-prompt alias flow.

Covers acceptance criteria AC1, AC2, AC3, AC4, AC5, AC9 of slice #400.
Tests drive the Typer runner end-to-end and verify the prompt default,
uniqueness gate (pre-PKCE), reserved-on-custom guard, malformed
re-prompt cap, and the ``display_long``-formatted success line.
"""

import time
from pathlib import Path
from typing import Any

from mockito import mock, verify, when

import smartbroker_plus_sdk._cli._auth_cmd as auth_cmd_mod
from smartbroker_plus_sdk._auth._active_credential._active_credential_store import (
    ActiveCredentialStore,
)
from smartbroker_plus_sdk._auth._credential_prefs import (
    CredentialPreferences,
    CredentialPreferencesStore,
)
from smartbroker_plus_sdk._auth._environments import Environment, resolve
from smartbroker_plus_sdk._auth._token_cache._cached_token import CachedToken
from smartbroker_plus_sdk._auth._token_cache._file_token_cache import FileTokenCache
from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk._client import SmartbrokerClient
from smartbroker_plus_sdk._models._auth import TokenResponse

_CLIENT_ID = "test-client"
_CLIENT_SECRET = "test-secret"
_CUSTOM_AUTH_BASE = "https://auth.example.com/realms/x"
_CUSTOM_API_BASE = "https://api.example.com"


def _fake_token() -> TokenResponse:
    return TokenResponse(
        access_token="new_access",
        refresh_token="new_refresh",
        expires_in=3600,
        token_type="Bearer",
    )


def _fresh_token() -> CachedToken:
    return CachedToken(
        access_token="access",
        refresh_token="refresh",
        expires_at=time.time() + 3600,
    )


def _wire_pkce(runner_obj: Any) -> Any:
    fake_client = mock(SmartbrokerClient)
    when(auth_cmd_mod).make_client_no_auth(...).thenReturn(fake_client)
    when(auth_cmd_mod).wait_for_authorization_code(...).thenReturn("code")
    when(fake_client).exchange_authorization_code(...).thenReturn(_fake_token())
    return fake_client


def _sand_base() -> str:
    return resolve(Environment.SAND).api_base_url


def _prod_base() -> str:
    return resolve(Environment.PROD).api_base_url


class TestAliasPromptDefaultSandEnv:
    """AC1 — sand login prompts with default ``sand``; persists alias=sand."""

    def test_default_alias_for_sand_env_persists_sand(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _wire_pkce(runner)

        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "--client-id",
                _CLIENT_ID,
                "--client-secret",
                _CLIENT_SECRET,
                "auth",
                "login",
                "--env",
                "sand",
            ],
            # consent prompt → y; alias prompt → accept default (empty Enter)
            input="y\n\n",
        )

        assert result.exit_code == 0
        prefs_store = CredentialPreferencesStore(tmp_path)
        key = f"{_sand_base()}|{_CLIENT_ID}"
        pref = prefs_store.load(key)
        assert pref is not None
        assert pref.alias == "sand"

    def test_success_message_uses_display_long(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _wire_pkce(runner)

        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "--client-id",
                _CLIENT_ID,
                "--client-secret",
                _CLIENT_SECRET,
                "auth",
                "login",
                "--env",
                "sand",
            ],
            input="y\n\n",
        )

        assert result.exit_code == 0
        expected = f"Logged in as sand ({_CLIENT_ID} @ {_sand_base()})"
        assert expected in result.output


class TestAliasPromptDefaultCustom:
    """AC2 — custom-URL login prompts with hostname-derived default."""

    def test_default_alias_is_auth_base_hostname(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _wire_pkce(runner)

        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "--base-url",
                _CUSTOM_API_BASE,
                "--client-id",
                _CLIENT_ID,
                "--client-secret",
                _CLIENT_SECRET,
                "--auth-base-url",
                _CUSTOM_AUTH_BASE,
                "auth",
                "login",
            ],
            # consent y, then accept default alias (empty)
            input="y\n\n",
        )

        assert result.exit_code == 0
        prefs_store = CredentialPreferencesStore(tmp_path)
        key = f"{_CUSTOM_API_BASE}|{_CLIENT_ID}"
        pref = prefs_store.load(key)
        assert pref is not None
        assert pref.alias == "auth.example.com"


class TestReservedAliasOnCustom:
    """AC3 — reserved alias on custom-URL login aborts before PKCE."""

    def test_typing_sand_on_custom_aborts_with_message(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _wire_pkce(runner)

        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "--base-url",
                _CUSTOM_API_BASE,
                "--client-id",
                _CLIENT_ID,
                "--client-secret",
                _CLIENT_SECRET,
                "--auth-base-url",
                _CUSTOM_AUTH_BASE,
                "auth",
                "login",
            ],
            input="y\nsand\n",
        )

        assert result.exit_code == 1
        assert "'sand' is a reserved alias for the canonical sand environment" in (
            result.output + result.stderr
        )
        verify(auth_cmd_mod, times=0).wait_for_authorization_code(...)

    def test_typing_prod_on_custom_aborts_with_message(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _wire_pkce(runner)

        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "--base-url",
                _CUSTOM_API_BASE,
                "--client-id",
                _CLIENT_ID,
                "--client-secret",
                _CLIENT_SECRET,
                "--auth-base-url",
                _CUSTOM_AUTH_BASE,
                "auth",
                "login",
            ],
            input="y\nprod\n",
        )

        assert result.exit_code == 1
        assert "'prod' is a reserved alias for the canonical prod environment" in (
            result.output + result.stderr
        )
        verify(auth_cmd_mod, times=0).wait_for_authorization_code(...)


class TestAliasUniquenessGate:
    """AC4 — alias clash with another cached credential aborts before PKCE."""

    def _seed_existing_prod_alias(self, tmp_path: Path) -> None:
        prefs_store = CredentialPreferencesStore(tmp_path)
        prefs_store.save(
            f"{_prod_base()}|other-client",
            CredentialPreferences(
                schema_version=1,
                environment="prod",
                auth_base_override=None,
                alias="prod",
            ),
        )
        cache = FileTokenCache(tmp_path)
        cache.save(f"{_prod_base()}|other-client", _fresh_token())

    def test_clash_aborts_with_message_before_pkce(
        self, runner: Any, tmp_path: Path
    ) -> None:
        self._seed_existing_prod_alias(tmp_path)
        _wire_pkce(runner)

        # Custom-URL login, user types "prod" — would collide with seeded alias.
        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "--base-url",
                _CUSTOM_API_BASE,
                "--client-id",
                _CLIENT_ID,
                "--client-secret",
                _CLIENT_SECRET,
                "--auth-base-url",
                _CUSTOM_AUTH_BASE,
                "auth",
                "login",
            ],
            input="y\nprod\n",
        )

        # Reserved-on-custom triggers first for "prod"; pick a non-reserved
        # alias that nevertheless collides with an existing aliased row.
        assert result.exit_code == 1
        verify(auth_cmd_mod, times=0).wait_for_authorization_code(...)

    def test_non_reserved_clash_aborts_with_message_before_pkce(
        self, runner: Any, tmp_path: Path
    ) -> None:
        prefs_store = CredentialPreferencesStore(tmp_path)
        prefs_store.save(
            f"{_CUSTOM_API_BASE}|other-client",
            CredentialPreferences(
                schema_version=1,
                environment=None,
                auth_base_override=_CUSTOM_AUTH_BASE,
                alias="my-broker",
            ),
        )
        cache = FileTokenCache(tmp_path)
        cache.save(f"{_CUSTOM_API_BASE}|other-client", _fresh_token())

        _wire_pkce(runner)

        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "--base-url",
                _CUSTOM_API_BASE,
                "--client-id",
                _CLIENT_ID,
                "--client-secret",
                _CLIENT_SECRET,
                "--auth-base-url",
                _CUSTOM_AUTH_BASE,
                "auth",
                "login",
            ],
            input="y\nmy-broker\n",
        )

        assert result.exit_code == 1
        combined = " ".join((result.output + result.stderr).split())
        assert (
            "alias 'my-broker' is already used by another credential"
            " — see 'sbplus auth list'" in combined
        )
        verify(auth_cmd_mod, times=0).wait_for_authorization_code(...)


class TestMalformedAliasReprompt:
    """AC5 — malformed alias re-prompts up to 3 times then aborts exit 1."""

    def test_three_malformed_then_abort(self, runner: Any, tmp_path: Path) -> None:
        _wire_pkce(runner)

        # Three malformed entries (uppercase, contains pipe, has whitespace).
        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "--base-url",
                _CUSTOM_API_BASE,
                "--client-id",
                _CLIENT_ID,
                "--client-secret",
                _CLIENT_SECRET,
                "--auth-base-url",
                _CUSTOM_AUTH_BASE,
                "auth",
                "login",
            ],
            input="y\nBadCase\na|b\nhas space\n",
        )

        assert result.exit_code == 1
        verify(auth_cmd_mod, times=0).wait_for_authorization_code(...)
        # Make sure nothing got persisted.
        key = f"{_CUSTOM_API_BASE}|{_CLIENT_ID}"
        assert FileTokenCache(tmp_path).load(key) is None
        assert ActiveCredentialStore(tmp_path).load() is None


class TestSharedAliasPromptBranchRemoved:
    """AC9 — login no longer has the ``if is_custom: ... else: alias = None`` branch.

    Structural test: the alias prompt path is shared by all login modes —
    enforced behaviourally by AC1 (sand env persists alias=sand) and by
    grepping the source for the eliminated branch.
    """

    def test_source_does_not_contain_legacy_branch(self) -> None:
        import inspect

        source = inspect.getsource(auth_cmd_mod)
        # The old branch wrote ``alias = None`` directly inside the login
        # command. The shared prompt path must replace it.
        assert "alias = None" not in source
        assert "alias: str | None = None" not in source


def _seed_cached_credential(
    tmp_path: Path,
    *,
    base_url: str,
    alias: str,
    environment: str | None,
    token: CachedToken,
) -> str:
    """Seed a token-cache entry, a prefs row, and the active pointer."""
    key = f"{base_url}|{_CLIENT_ID}"
    FileTokenCache(tmp_path).save(key, token)
    CredentialPreferencesStore(tmp_path).save(
        key,
        CredentialPreferences(
            schema_version=1,
            environment=environment,
            auth_base_override=None,
            alias=alias,
        ),
    )
    return key


class TestActivateOrPkceCanonicalSuccessLine:
    """Anti-regression: ``_activate_or_pkce`` re-use paths emit display_long.

    Closes the snapshot-coverage gap called out in PRD #397 capstone F10:
    the three branches inside ``_activate_or_pkce`` (cached-valid-token,
    refresh-token success, PKCE fallback) previously emitted
    ``{client_id} @ {base_url}`` without the alias. These tests lock the
    canonical ``<alias> (<client-id> @ <base-url>)`` shape on each branch.
    """

    def test_cached_valid_token_branch_uses_display_long(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _seed_cached_credential(
            tmp_path,
            base_url=_sand_base(),
            alias="sand",
            environment="sand",
            token=_fresh_token(),
        )

        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "--client-id",
                _CLIENT_ID,
                "--client-secret",
                _CLIENT_SECRET,
                "auth",
                "login",
                "--env",
                "sand",
            ],
            input="\n",
        )

        assert result.exit_code == 0
        expected = f"Logged in as sand ({_CLIENT_ID} @ {_sand_base()})"
        assert expected in result.output

    def test_refresh_success_branch_uses_display_long(
        self, runner: Any, tmp_path: Path
    ) -> None:
        expired_with_refresh = CachedToken(
            access_token="old",
            refresh_token="rt",
            expires_at=time.time() - 60,
            client_secret=_CLIENT_SECRET,
        )
        _seed_cached_credential(
            tmp_path,
            base_url=_sand_base(),
            alias="sand",
            environment="sand",
            token=expired_with_refresh,
        )
        # Stub the refresh client so the refresh branch succeeds.
        fake_client = mock(SmartbrokerClient)
        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(fake_client)
        when(fake_client).set_credentials(...).thenReturn(None)
        when(fake_client).refresh_access_token().thenReturn(_fake_token())

        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "--client-id",
                _CLIENT_ID,
                "--client-secret",
                _CLIENT_SECRET,
                "auth",
                "login",
                "--env",
                "sand",
            ],
            input="\n",
        )

        assert result.exit_code == 0
        expected = f"Logged in as sand ({_CLIENT_ID} @ {_sand_base()})"
        assert expected in result.output

    def test_pkce_fallback_branch_uses_display_long(
        self, runner: Any, tmp_path: Path
    ) -> None:
        expired_no_refresh = CachedToken(
            access_token="old",
            refresh_token="",
            expires_at=time.time() - 60,
        )
        _seed_cached_credential(
            tmp_path,
            base_url=_sand_base(),
            alias="sand",
            environment="sand",
            token=expired_no_refresh,
        )
        _wire_pkce(runner)

        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "--client-id",
                _CLIENT_ID,
                "--client-secret",
                _CLIENT_SECRET,
                "auth",
                "login",
                "--env",
                "sand",
            ],
            input="\n",
        )

        assert result.exit_code == 0
        expected = f"Logged in as sand ({_CLIENT_ID} @ {_sand_base()})"
        assert expected in result.output


class TestReplaceCredentialsPromptRendersCanonicalLabel:
    """Anti-regression for F3: the env-singleton replace-prompt now names
    the existing entry via ``display_long``, not an ad-hoc ``client_id:``
    f-string.
    """

    def test_replace_prompt_contains_canonical_form_then_aborts_on_no(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _seed_cached_credential(
            tmp_path,
            base_url=_sand_base(),
            alias="sand",
            environment="sand",
            token=_fresh_token(),
        )

        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "--client-id",
                "different-client",
                "--client-secret",
                _CLIENT_SECRET,
                "auth",
                "login",
                "--env",
                "sand",
            ],
            input="N\n",
        )

        # Different client_id under env=sand triggers the replace prompt.
        # The prompt text must render the existing entry's canonical label
        # — alias and base URL together, not a bare client_id literal.
        canonical = f"sand ({_CLIENT_ID} @ {_sand_base()})"
        assert canonical in result.output
        assert "client_id:" not in result.output
        assert result.exit_code == 1
