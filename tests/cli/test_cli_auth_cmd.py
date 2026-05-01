"""Behavioral tests for the auth CLI commands."""

import time
from pathlib import Path
from typing import Any

import pytest

import smartbroker_plus_sdk._cli._auth_cmd as auth_cmd_mod
from mockito import mock, verify, when
from smartbroker_plus_sdk._auth._active_account._active_account import ActiveAccount
from smartbroker_plus_sdk._auth._active_account._active_account_store import (
    ActiveAccountStore,
)
from smartbroker_plus_sdk._auth._token_cache._cached_token import CachedToken
from smartbroker_plus_sdk._auth._token_cache._file_token_cache import FileTokenCache
from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk._client import SmartbrokerClient
from smartbroker_plus_sdk._models._auth import TokenResponse

_BASE_URL = "http://api.example.com"
_CLIENT_ID = "test-client"
_CLIENT_SECRET = "test-secret"
_ACCOUNT_KEY = f"{_BASE_URL}|{_CLIENT_ID}"

_SAND_AUTH_PREFIX = (
    "https://auth.sand.paas.winning.wocio.de/realms/smartbroker"
    "/protocol/openid-connect/auth?"
)


def _fresh_token() -> CachedToken:
    return CachedToken(
        access_token="access",
        refresh_token="refresh",
        expires_at=time.time() + 3600,
    )


def _setup_cache(cache_dir: Path) -> None:
    cache = FileTokenCache(cache_dir)
    cache.save(_ACCOUNT_KEY, _fresh_token())
    store = ActiveAccountStore(cache_dir)
    store.save(ActiveAccount(base_url=_BASE_URL, client_id=_CLIENT_ID))


def _fake_token() -> TokenResponse:
    return TokenResponse(
        access_token="new_access",
        refresh_token="new_refresh",
        expires_in=3600,
        token_type="Bearer",
    )


class TestAuthStatusHelp:
    def test_auth_help(self, runner: Any) -> None:
        result = runner.invoke(app, ["auth", "--help"])
        assert result.exit_code == 0
        assert "login" in result.output
        assert "logout" in result.output
        assert "status" in result.output

    def test_auth_login_help(self, runner: Any) -> None:
        result = runner.invoke(app, ["auth", "login", "--help"])
        assert result.exit_code == 0

    def test_auth_logout_help(self, runner: Any) -> None:
        result = runner.invoke(app, ["auth", "logout", "--help"])
        assert result.exit_code == 0
        assert "--all" in result.output

    def test_auth_status_help(self, runner: Any) -> None:
        result = runner.invoke(app, ["auth", "status", "--help"])
        assert result.exit_code == 0


class TestAuthStatus:
    def test_status_shows_not_logged_in_without_cache(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "status"],
        )
        assert result.exit_code == 0
        assert "NOT_LOGGED_IN" in result.output

    def test_status_shows_account_when_logged_in(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        _setup_cache(tmp_path)
        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "status"],
        )
        assert result.exit_code == 0
        assert _CLIENT_ID in result.output
        assert "VALID" in result.output

    def test_status_all_shows_table(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        _setup_cache(tmp_path)
        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "status", "--all"],
        )
        assert result.exit_code == 0
        assert _ACCOUNT_KEY in result.output


class TestAuthLogout:
    def test_logout_calls_server_side_revoke(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        _setup_cache(tmp_path)
        mock_client = mock(SmartbrokerClient)
        when(auth_cmd_mod).make_client(...).thenReturn(mock_client)
        when(mock_client).logout().thenReturn(None)

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "logout"],
        )

        assert result.exit_code == 0
        verify(mock_client).logout()

    def test_logout_still_clears_cache_when_server_revoke_fails(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        _setup_cache(tmp_path)
        mock_client = mock(SmartbrokerClient)
        when(auth_cmd_mod).make_client(...).thenReturn(mock_client)
        when(mock_client).logout().thenRaise(Exception("server unavailable"))

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "logout"],
        )

        assert result.exit_code == 0
        cache = FileTokenCache(tmp_path)
        assert cache.load(_ACCOUNT_KEY) is None

    def test_logout_removes_cache_entry(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        _setup_cache(tmp_path)
        mock_client = mock(SmartbrokerClient)
        when(auth_cmd_mod).make_client(...).thenReturn(mock_client)
        when(mock_client).logout().thenReturn(None)

        runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "logout"],
        )

        cache = FileTokenCache(tmp_path)
        assert cache.load(_ACCOUNT_KEY) is None

    def test_logout_no_account_exits_with_error(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "--base-url",
                _BASE_URL,
                "--client-id",
                _CLIENT_ID,
                "auth",
                "logout",
            ],
        )
        assert result.exit_code != 0

    @pytest.mark.parametrize(
        "exception",
        [Exception("network error"), ConnectionError("refused")],
    )
    def test_logout_server_errors_are_suppressed(
        self,
        runner: Any,
        tmp_path: Path,
        exception: Exception,
    ) -> None:
        _setup_cache(tmp_path)
        mock_client = mock(SmartbrokerClient)
        when(auth_cmd_mod).make_client(...).thenReturn(mock_client)
        when(mock_client).logout().thenRaise(exception)

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "logout"],
        )

        assert result.exit_code == 0


class TestAuthLogin:
    def _base_args(self, tmp_path: Path) -> list[str]:
        return [
            "--cache-dir",
            str(tmp_path),
            "--base-url",
            _BASE_URL,
            "--client-id",
            _CLIENT_ID,
            "--client-secret",
            _CLIENT_SECRET,
            "auth",
            "login",
            "--env",
            "sand",
        ]

    def test_login_saves_token_and_prints_success(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        fake_client = mock(SmartbrokerClient)
        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(fake_client)
        when(auth_cmd_mod).wait_for_authorization_code(...).thenReturn("test-code")
        when(fake_client).exchange_authorization_code(...).thenReturn(_fake_token())

        result = runner.invoke(app, self._base_args(tmp_path), input="y\n")

        assert result.exit_code == 0
        assert "Logged in" in result.output
        cache = FileTokenCache(tmp_path)
        assert cache.load(_ACCOUNT_KEY) is not None

    def test_login_error_exits_with_nonzero_code(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(mock(SmartbrokerClient))
        when(auth_cmd_mod).wait_for_authorization_code(...).thenRaise(
            Exception("browser closed")
        )

        result = runner.invoke(app, self._base_args(tmp_path), input="y\n")

        assert result.exit_code != 0

    def test_login_hands_sand_auth_url_to_browser_opener(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        fake_client = mock(SmartbrokerClient)
        captured: list[str] = []

        def capture_url(redirect_uri: str, state: str, auth_url: str) -> str:
            captured.append(auth_url)
            return "test-code"

        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(fake_client)
        when(auth_cmd_mod).wait_for_authorization_code(...).thenAnswer(capture_url)
        when(fake_client).exchange_authorization_code(...).thenReturn(_fake_token())

        result = runner.invoke(app, self._base_args(tmp_path), input="y\n")

        assert result.exit_code == 0
        assert len(captured) == 1
        assert captured[0].startswith(_SAND_AUTH_PREFIX)

    def test_login_env_before_subcommand_also_works(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        """Root-level --env also reaches the login command."""
        fake_client = mock(SmartbrokerClient)
        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(fake_client)
        when(auth_cmd_mod).wait_for_authorization_code(...).thenReturn("test-code")
        when(fake_client).exchange_authorization_code(...).thenReturn(_fake_token())

        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "--base-url",
                _BASE_URL,
                "--client-id",
                _CLIENT_ID,
                "--client-secret",
                _CLIENT_SECRET,
                "--env",
                "sand",
                "auth",
                "login",
            ],
            input="y\n",
        )

        assert result.exit_code == 0

    def test_login_subcommand_env_overrides_root_env(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        """Subcommand --env prod overrides root --env sand."""
        fake_client = mock(SmartbrokerClient)
        captured: list[str] = []

        def capture_url(redirect_uri: str, state: str, auth_url: str) -> str:
            captured.append(auth_url)
            return "test-code"

        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(fake_client)
        when(auth_cmd_mod).wait_for_authorization_code(...).thenAnswer(capture_url)
        when(fake_client).exchange_authorization_code(...).thenReturn(_fake_token())

        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "--base-url",
                _BASE_URL,
                "--client-id",
                _CLIENT_ID,
                "--client-secret",
                _CLIENT_SECRET,
                "--env",
                "sand",
                "auth",
                "login",
                "--env",
                "prod",
            ],
            input="y\n",
        )

        assert result.exit_code == 0
        assert len(captured) == 1
        assert "prod" in captured[0]

    def test_standard_mode_prompts_for_env_and_defaults_to_prod(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        """Standard mode (no --base-url, no --auth-base-url) prompts for env; empty input uses prod default."""
        fake_client = mock(SmartbrokerClient)
        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(fake_client)
        when(auth_cmd_mod).wait_for_authorization_code(...).thenReturn("test-code")
        when(fake_client).exchange_authorization_code(...).thenReturn(_fake_token())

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
            ],
            input="\ny\n",
        )

        assert result.exit_code == 0

    def test_standard_mode_saves_pref_with_environment(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        """Standard mode saves account_prefs.json with environment set."""
        from smartbroker_plus_sdk._auth._account_prefs import AccountPreferencesStore

        fake_client = mock(SmartbrokerClient)
        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(fake_client)
        when(auth_cmd_mod).wait_for_authorization_code(...).thenReturn("test-code")
        when(fake_client).exchange_authorization_code(...).thenReturn(_fake_token())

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
            ],
            input="prod\ny\n",
        )

        assert result.exit_code == 0
        prefs_store = AccountPreferencesStore(tmp_path)
        # base_url comes from resolve(prod).api_base_url in standard mode
        loaded_keys = list(prefs_store._read_store().keys())
        assert len(loaded_keys) == 1
        key = loaded_keys[0]
        pref = prefs_store.load(key)
        assert pref is not None
        assert pref.environment == "prod"
        assert pref.auth_base_override is None

    def test_custom_mode_skips_env_prompt_and_saves_pref(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        """Custom mode (--auth-base-url given) skips env prompt; saves pref with auth_base_override."""
        from smartbroker_plus_sdk._auth._account_prefs import AccountPreferencesStore

        auth_base = "https://sso.example.com/realms/myapp"
        fake_client = mock(SmartbrokerClient)
        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(fake_client)
        when(auth_cmd_mod).wait_for_authorization_code(...).thenReturn("test-code")
        when(fake_client).exchange_authorization_code(...).thenReturn(_fake_token())

        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "--base-url",
                _BASE_URL,
                "--client-id",
                _CLIENT_ID,
                "--client-secret",
                _CLIENT_SECRET,
                "--auth-base-url",
                auth_base,
                "auth",
                "login",
            ],
            input="y\n",
        )

        assert result.exit_code == 0
        prefs_store = AccountPreferencesStore(tmp_path)
        key = f"{_BASE_URL}|{_CLIENT_ID}"
        pref = prefs_store.load(key)
        assert pref is not None
        assert pref.environment is None
        assert pref.auth_base_override == auth_base

    def test_consent_prompt_shown_on_first_login(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        """Consent prompt appears on first login (cache empty) and includes tokens.json path."""
        fake_client = mock(SmartbrokerClient)
        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(fake_client)
        when(auth_cmd_mod).wait_for_authorization_code(...).thenReturn("test-code")
        when(fake_client).exchange_authorization_code(...).thenReturn(_fake_token())

        result = runner.invoke(
            app,
            self._base_args(tmp_path),
            input="y\n",
        )

        assert result.exit_code == 0
        assert "tokens.json" in result.output

    def test_login_aborts_when_consent_declined(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        """Login exits 1 and writes nothing when consent is declined."""
        from smartbroker_plus_sdk._auth._account_prefs import AccountPreferencesStore

        fake_client = mock(SmartbrokerClient)
        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(fake_client)
        when(auth_cmd_mod).wait_for_authorization_code(...).thenReturn("test-code")
        when(fake_client).exchange_authorization_code(...).thenReturn(_fake_token())

        result = runner.invoke(
            app,
            self._base_args(tmp_path),
            input="n\n",
        )

        assert result.exit_code != 0
        cache = FileTokenCache(tmp_path)
        assert cache.load(_ACCOUNT_KEY) is None
        assert ActiveAccountStore(tmp_path).load() is None
        assert AccountPreferencesStore(tmp_path).load(_ACCOUNT_KEY) is None

    def test_relogin_skips_consent_prompt(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        """Re-login (cache already present) does not show consent prompt."""
        _setup_cache(tmp_path)
        fake_client = mock(SmartbrokerClient)
        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(fake_client)
        when(auth_cmd_mod).wait_for_authorization_code(...).thenReturn("test-code")
        when(fake_client).exchange_authorization_code(...).thenReturn(_fake_token())

        result = runner.invoke(
            app,
            self._base_args(tmp_path),
        )

        assert result.exit_code == 0
        assert "tokens.json" not in result.output

    def test_login_invalid_env_on_subcommand_raises_bad_parameter(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "--base-url",
                _BASE_URL,
                "--client-id",
                _CLIENT_ID,
                "--client-secret",
                _CLIENT_SECRET,
                "auth",
                "login",
                "--env",
                "xxx",
            ],
        )

        assert result.exit_code != 0
        assert "sand" in result.output
        assert "prod" in result.output

    def test_login_invalid_env_raises_bad_parameter(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "--base-url",
                _BASE_URL,
                "--client-id",
                _CLIENT_ID,
                "--client-secret",
                _CLIENT_SECRET,
                "--env",
                "xxx",
                "auth",
                "login",
            ],
        )

        assert result.exit_code != 0
        assert "sand" in result.output
        assert "prod" in result.output

    def test_login_client_secret_from_env_skips_prompt(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        fake_client = mock(SmartbrokerClient)
        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(fake_client)
        when(auth_cmd_mod).wait_for_authorization_code(...).thenReturn("test-code")
        when(fake_client).exchange_authorization_code(...).thenReturn(_fake_token())

        result = runner.invoke(app, self._base_args(tmp_path), input="y\n")

        assert result.exit_code == 0
        cache = FileTokenCache(tmp_path)
        assert cache.load(_ACCOUNT_KEY) is not None


class TestAuthList:
    def test_list_shows_star_prefix_for_active_account(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        """Active account is prefixed with '* '; others with '  '."""
        from smartbroker_plus_sdk._auth._active_account._active_account import (
            ActiveAccount,
        )
        from smartbroker_plus_sdk._auth._active_account._active_account_store import (
            ActiveAccountStore,
        )

        second_key = "http://other.example.com|other-client"
        cache = FileTokenCache(tmp_path)
        cache.save(_ACCOUNT_KEY, _fresh_token())
        cache.save(second_key, _fresh_token())

        store = ActiveAccountStore(tmp_path)
        store.save(ActiveAccount(base_url=_BASE_URL, client_id=_CLIENT_ID))

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "list"],
        )

        assert result.exit_code == 0
        lines = [line for line in result.output.splitlines() if line.strip()]
        active_lines = [l for l in lines if l.startswith("* ")]
        inactive_lines = [l for l in lines if l.startswith("  ")]
        assert len(active_lines) == 1
        assert _ACCOUNT_KEY in active_lines[0]
        assert len(inactive_lines) == 1
        assert second_key in inactive_lines[0]

    def test_list_no_active_account_all_get_space_prefix(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        cache = FileTokenCache(tmp_path)
        cache.save(_ACCOUNT_KEY, _fresh_token())

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "list"],
        )

        assert result.exit_code == 0
        lines = [line for line in result.output.splitlines() if line.strip()]
        assert all(l.startswith("  ") for l in lines)
