"""Which client secret an existing credential's PKCE fallback sends (#826)."""

import time
from pathlib import Path
from typing import Any

import pytest
import typer

import smartbroker_plus_sdk._cli._auth_cmd as auth_cmd_mod
import smartbroker_plus_sdk._cli._client_factory as client_factory_mod
import smartbroker_plus_sdk._cli._prompts as prompts_mod
from mockito import mock, verify, when
from smartbroker_plus_sdk import CachedToken
from smartbroker_plus_sdk import FileTokenCache
from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk import SmartbrokerClient
from smartbroker_plus_sdk import TokenResponse


def _fake_token() -> TokenResponse:
    return TokenResponse(
        access_token="new_access",
        refresh_token="new_refresh",
        expires_in=3600,
        token_type="Bearer",
    )


_SUPPLIED_SECRET = "supplied-secret"  # pragma: allowlist secret
_CACHED_SECRET = "cached-secret"  # pragma: allowlist secret
_TYPED_SECRET = "typed-secret"  # pragma: allowlist secret
_SAND_CLIENT_ID = "sand-client"
_SECRET_ENV = "SMARTBROKER_CLIENT_SECRET"  # pragma: allowlist secret


class TestPkceFallbackClientSecret:
    """Which client secret an existing credential's PKCE fallback sends.

    Regression for #826: ``logout`` leaves the preferences row without a
    token, and the fallback used to send an empty secret, which a
    confidential client's authorization server rejects.
    """

    @pytest.fixture(autouse=True)
    def _no_inherited_secret(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv(_SECRET_ENV, raising=False)

    def _sand_key(self) -> str:
        from smartbroker_plus_sdk import Environment, resolve_environment

        sand_base = resolve_environment(Environment.SAND).api_base_url
        return f"{sand_base}|{_SAND_CLIENT_ID}"

    def _setup_sand_prefs(self, tmp_path: Path) -> str:
        from smartbroker_plus_sdk._auth._credential_prefs import (
            CredentialPreferences,
            CredentialPreferencesStore,
        )

        key = self._sand_key()
        CredentialPreferencesStore(tmp_path).save(
            key,
            CredentialPreferences(
                schema_version=1,
                environment="sand",
                auth_base_override=None,
                alias="sand",
            ),
        )
        return key

    def _setup_expired_sand_token(
        self, tmp_path: Path, *, client_secret: str | None = _CACHED_SECRET
    ) -> str:
        key = self._setup_sand_prefs(tmp_path)
        FileTokenCache(tmp_path).save(
            key,
            CachedToken(
                access_token="old",
                refresh_token="old-refresh",
                expires_at=time.time() - 3600,
                client_secret=client_secret,
            ),
        )
        return key

    def _wire_pkce(self, *, refresh_fails: bool = False) -> tuple[Any, list[str]]:
        """Stub the flow; record the secret each client is built with."""
        fake_client = mock(SmartbrokerClient)
        secrets_seen: list[str] = []

        def build_client(
            _credential: Any, _endpoints: Any, client_secret: str, _timeout: float
        ) -> Any:
            secrets_seen.append(client_secret)
            return fake_client

        when(auth_cmd_mod).make_client_no_auth(...).thenAnswer(build_client)
        when(client_factory_mod).make_client_no_auth(...).thenAnswer(build_client)
        when(auth_cmd_mod).wait_for_authorization_code(...).thenReturn("code")
        when(fake_client).exchange_authorization_code(...).thenReturn(_fake_token())
        if refresh_fails:
            when(fake_client).set_credentials(...).thenReturn(None)
            when(fake_client).refresh_access_token().thenRaise(
                Exception("refresh failed")
            )
        return fake_client, secrets_seen

    def _login_sand(
        self,
        runner: Any,
        tmp_path: Path,
        *,
        secret: str | None = None,
        non_interactive: bool = False,
    ) -> Any:
        args = ["--cache-dir", str(tmp_path)]
        if secret is not None:
            args += ["--client-secret", secret]
        if non_interactive:
            args.append("--non-interactive")
        return runner.invoke(app, [*args, "auth", "login", "--env", "sand"])

    def test_preferences_only_credential_exchanges_with_the_supplied_secret(
        self, runner: Any, tmp_path: Path
    ) -> None:
        self._setup_sand_prefs(tmp_path)
        fake_client, secrets_seen = self._wire_pkce()

        result = self._login_sand(runner, tmp_path, secret=_SUPPLIED_SECRET)

        assert result.exit_code == 0, result.output
        assert secrets_seen == [_SUPPLIED_SECRET]
        verify(fake_client, times=1).exchange_authorization_code(...)

    def test_preferences_only_credential_prompts_for_the_secret_on_a_tty(
        self, runner: Any, tmp_path: Path
    ) -> None:
        self._setup_sand_prefs(tmp_path)
        fake_client, secrets_seen = self._wire_pkce()
        when(prompts_mod).stdin_is_tty().thenReturn(True)
        when(typer).prompt("Client secret", hide_input=True).thenReturn(_TYPED_SECRET)

        result = self._login_sand(runner, tmp_path)

        assert result.exit_code == 0, result.output
        assert secrets_seen == [_TYPED_SECRET]
        verify(fake_client, times=1).exchange_authorization_code(...)

    def test_preferences_only_credential_without_a_tty_fails_before_the_exchange(
        self, runner: Any, tmp_path: Path
    ) -> None:
        self._setup_sand_prefs(tmp_path)
        fake_client, _ = self._wire_pkce()

        result = self._login_sand(runner, tmp_path)

        assert result.exit_code != 0
        assert "Client secret is required" in result.output
        verify(fake_client, times=0).exchange_authorization_code(...)

    def test_non_interactive_run_fails_instead_of_prompting_on_a_tty(
        self, runner: Any, tmp_path: Path
    ) -> None:
        self._setup_sand_prefs(tmp_path)
        fake_client, _ = self._wire_pkce()
        when(prompts_mod).stdin_is_tty().thenReturn(True)
        when(typer).prompt(...).thenReturn(_TYPED_SECRET)

        result = self._login_sand(runner, tmp_path, non_interactive=True)

        assert result.exit_code != 0
        assert "Client secret is required" in result.output
        verify(typer, times=0).prompt(...)
        verify(fake_client, times=0).exchange_authorization_code(...)

    def test_failed_refresh_falls_back_with_the_cached_secret_without_prompting(
        self, runner: Any, tmp_path: Path
    ) -> None:
        self._setup_expired_sand_token(tmp_path)
        _, secrets_seen = self._wire_pkce(refresh_fails=True)
        when(prompts_mod).stdin_is_tty().thenReturn(True)
        when(typer).prompt(...).thenReturn(_TYPED_SECRET)

        result = self._login_sand(runner, tmp_path)

        assert result.exit_code == 0, result.output
        assert secrets_seen[-1] == _CACHED_SECRET
        verify(typer, times=0).prompt(...)

    def test_supplied_secret_outranks_the_cached_one_on_the_fallback(
        self, runner: Any, tmp_path: Path
    ) -> None:
        self._setup_expired_sand_token(tmp_path)
        _, secrets_seen = self._wire_pkce(refresh_fails=True)

        result = self._login_sand(runner, tmp_path, secret=_SUPPLIED_SECRET)

        assert result.exit_code == 0, result.output
        assert secrets_seen[-1] == _SUPPLIED_SECRET

    def test_environment_secret_outranks_the_cached_one_on_the_fallback(
        self, runner: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv(_SECRET_ENV, _SUPPLIED_SECRET)
        self._setup_expired_sand_token(tmp_path)
        _, secrets_seen = self._wire_pkce(refresh_fails=True)

        result = self._login_sand(runner, tmp_path)

        assert result.exit_code == 0, result.output
        assert secrets_seen[-1] == _SUPPLIED_SECRET

    def test_picker_selection_keeps_its_cached_secret_over_the_environment_one(
        self, runner: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv(_SECRET_ENV, _SUPPLIED_SECRET)
        self._setup_expired_sand_token(tmp_path)
        _, secrets_seen = self._wire_pkce(refresh_fails=True)

        result = runner.invoke(
            app, ["--cache-dir", str(tmp_path), "auth", "login"], input="1\n"
        )

        assert result.exit_code == 0, result.output
        assert secrets_seen[-1] == _CACHED_SECRET

    def test_picker_selection_without_a_cached_secret_prompts_instead_of_using_the_env(
        self, runner: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv(_SECRET_ENV, _SUPPLIED_SECRET)
        self._setup_expired_sand_token(tmp_path, client_secret=None)
        _, secrets_seen = self._wire_pkce(refresh_fails=True)
        when(prompts_mod).stdin_is_tty().thenReturn(True)
        when(typer).prompt("Select", default="2").thenReturn("1")
        when(typer).prompt("Client secret", hide_input=True).thenReturn(_TYPED_SECRET)

        result = runner.invoke(app, ["--cache-dir", str(tmp_path), "auth", "login"])

        assert result.exit_code == 0, result.output
        assert secrets_seen[-1] == _TYPED_SECRET

    @pytest.mark.parametrize(
        ("non_interactive", "expected"), [(False, True), (True, False)]
    )
    def test_paste_prompt_follows_the_shared_tty_probe(
        self, runner: Any, tmp_path: Path, non_interactive: bool, expected: bool
    ) -> None:
        self._setup_sand_prefs(tmp_path)
        self._wire_pkce()
        interactive_seen: list[bool] = []

        def wait(**kwargs: Any) -> str:
            interactive_seen.append(kwargs["interactive"])
            return "code"

        when(auth_cmd_mod).wait_for_authorization_code(...).thenAnswer(wait)
        when(prompts_mod).stdin_is_tty().thenReturn(True)

        result = self._login_sand(
            runner, tmp_path, secret=_SUPPLIED_SECRET, non_interactive=non_interactive
        )

        assert result.exit_code == 0, result.output
        assert interactive_seen == [expected]

    def test_fallback_login_caches_the_secret_it_used(
        self, runner: Any, tmp_path: Path
    ) -> None:
        key = self._setup_sand_prefs(tmp_path)
        self._wire_pkce()

        result = self._login_sand(runner, tmp_path, secret=_SUPPLIED_SECRET)

        assert result.exit_code == 0, result.output
        cached = FileTokenCache(tmp_path).load(key)
        assert cached is not None
        assert cached.client_secret == _SUPPLIED_SECRET
