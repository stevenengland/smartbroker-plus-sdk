"""Behavioral tests for the auth CLI commands."""

import time
from pathlib import Path
from typing import Any

import pytest
from rich.console import Console

import smartbroker_plus_sdk._cli._auth_cmd as auth_cmd_mod
from mockito import mock, verify, when
from smartbroker_plus_sdk import ActiveCredential
from smartbroker_plus_sdk._auth._credential_prefs import (
    CredentialPreferences,
    CredentialPreferencesStore,
)
from smartbroker_plus_sdk._cli._client_factory import stored_endpoints
from smartbroker_plus_sdk._cli._credential import CredentialEntry
from smartbroker_plus_sdk._cli._exceptions import CliConfigurationError
from smartbroker_plus_sdk import ActiveCredentialStore
from smartbroker_plus_sdk import CachedToken
from smartbroker_plus_sdk import FileTokenCache
from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk import SmartbrokerClient
from smartbroker_plus_sdk import TokenResponse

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
    store = ActiveCredentialStore(cache_dir)
    store.save(ActiveCredential(base_url=_BASE_URL, client_id=_CLIENT_ID))


def _setup_revocable_cache(cache_dir: Path) -> None:
    """Cache the active credential with what revoking it needs: a server and a secret."""
    FileTokenCache(cache_dir).save(
        _ACCOUNT_KEY,
        CachedToken(
            access_token="access",
            refresh_token="refresh",
            expires_at=time.time() + 3600,
            client_secret="cached-secret",  # pragma: allowlist secret
        ),
    )
    CredentialPreferencesStore(cache_dir).save(
        _ACCOUNT_KEY,
        CredentialPreferences(
            schema_version=1,
            environment="sand",
            auth_base_override=None,
            alias="sand",
        ),
    )
    ActiveCredentialStore(cache_dir).save(
        ActiveCredential(base_url=_BASE_URL, client_id=_CLIENT_ID)
    )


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
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # The table is exactly 80 columns wide, and Rich's legacy Windows
        # console renders one column narrower, which wraps the key cell.
        # The console reads its width once, at import, so swap it out.
        monkeypatch.setattr(  # mockito-allow: module attr
            auth_cmd_mod, "_console", Console(width=200)
        )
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
        _setup_revocable_cache(tmp_path)
        mock_client = mock(SmartbrokerClient)
        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(mock_client)
        when(auth_cmd_mod).make_cached_client(...).thenReturn(mock_client)
        when(mock_client).set_credentials(...).thenReturn(None)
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
        _setup_revocable_cache(tmp_path)
        mock_client = mock(SmartbrokerClient)
        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(mock_client)
        when(auth_cmd_mod).make_cached_client(...).thenReturn(mock_client)
        when(mock_client).set_credentials(...).thenReturn(None)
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
        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(mock_client)
        when(auth_cmd_mod).make_cached_client(...).thenReturn(mock_client)
        when(mock_client).set_credentials(...).thenReturn(None)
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
        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(mock_client)
        when(auth_cmd_mod).make_cached_client(...).thenReturn(mock_client)
        when(mock_client).set_credentials(...).thenReturn(None)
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
        when(auth_cmd_mod).make_cached_client(...).thenReturn(fake_client)
        when(auth_cmd_mod).wait_for_authorization_code(...).thenReturn("test-code")
        when(fake_client).exchange_authorization_code(...).thenReturn(_fake_token())

        result = runner.invoke(app, self._base_args(tmp_path), input="y\n\n")

        assert result.exit_code == 0
        assert "Logged in" in result.output
        cache = FileTokenCache(tmp_path)
        assert cache.load(_ACCOUNT_KEY) is not None

    def test_manual_flag_asks_the_browser_flow_to_prompt_straight_away(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        # Given a login asked to take the callback by hand
        fake_client = mock(SmartbrokerClient)
        captured: dict[str, object] = {}

        def capture_manual(**kwargs: object) -> str:
            captured.update(kwargs)
            return "test-code"

        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(fake_client)
        when(auth_cmd_mod).make_cached_client(...).thenReturn(fake_client)
        when(auth_cmd_mod).wait_for_authorization_code(...).thenAnswer(capture_manual)
        when(fake_client).exchange_authorization_code(...).thenReturn(_fake_token())

        # When --manual is given
        result = runner.invoke(
            app, [*self._base_args(tmp_path), "--manual"], input="y\n\n"
        )

        # Then the browser flow prompts without waiting for the offer
        assert result.exit_code == 0
        assert captured["manual"] is True

    def test_the_exchange_sends_the_advertised_redirect_uri(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        # Given a login completed by hand from a differently-addressed browser
        fake_client = mock(SmartbrokerClient)
        exchanged: dict[str, object] = {}

        def capture_exchange(**kwargs: object) -> Any:
            exchanged.update(kwargs)
            return _fake_token()

        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(fake_client)
        when(auth_cmd_mod).make_cached_client(...).thenReturn(fake_client)
        when(auth_cmd_mod).wait_for_authorization_code(...).thenReturn("pasted-code")
        when(fake_client).exchange_authorization_code(...).thenAnswer(capture_exchange)

        # When the login runs against an explicit redirect URI
        result = runner.invoke(
            app,
            [
                "--redirect-uri",
                "http://127.0.0.1:8765/callback",
                *self._base_args(tmp_path),
                "--manual",
            ],
            input="y\n\n",
        )

        # Then the advertised redirect URI is what the exchange carries
        assert result.exit_code == 0
        assert exchanged["redirect_uri"] == "http://127.0.0.1:8765/callback"

    def test_login_error_exits_with_nonzero_code(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(mock(SmartbrokerClient))
        when(auth_cmd_mod).make_cached_client(...).thenReturn(mock(SmartbrokerClient))
        when(auth_cmd_mod).wait_for_authorization_code(...).thenRaise(
            Exception("browser closed")
        )

        result = runner.invoke(app, self._base_args(tmp_path), input="y\n\n")

        assert result.exit_code != 0

    def test_login_hands_sand_auth_url_to_browser_opener(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        fake_client = mock(SmartbrokerClient)
        captured: list[str] = []

        def capture_url(auth_url: str, **kwargs: object) -> str:
            captured.append(auth_url)
            return "test-code"

        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(fake_client)
        when(auth_cmd_mod).make_cached_client(...).thenReturn(fake_client)
        when(auth_cmd_mod).wait_for_authorization_code(...).thenAnswer(capture_url)
        when(fake_client).exchange_authorization_code(...).thenReturn(_fake_token())

        result = runner.invoke(app, self._base_args(tmp_path), input="y\n\n")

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
        when(auth_cmd_mod).make_cached_client(...).thenReturn(fake_client)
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
            input="y\n\n",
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

        def capture_url(auth_url: str, **kwargs: object) -> str:
            captured.append(auth_url)
            return "test-code"

        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(fake_client)
        when(auth_cmd_mod).make_cached_client(...).thenReturn(fake_client)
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
            input="y\n\n",
        )

        assert result.exit_code == 0
        assert len(captured) == 1
        assert captured[0].startswith(
            "https://secure.smartbrokerplus.de/realms/smartbroker"
            "/protocol/openid-connect/auth?"
        )

    def test_standard_mode_prompts_for_env_and_defaults_to_prod(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        """Standard mode (no --base-url, no --auth-base-url) prompts for env; empty input uses prod default."""
        fake_client = mock(SmartbrokerClient)
        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(fake_client)
        when(auth_cmd_mod).make_cached_client(...).thenReturn(fake_client)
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
            input="\ny\n\n",
        )

        assert result.exit_code == 0

    def test_standard_mode_saves_pref_with_environment(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        """Standard mode saves credential_prefs.json with environment set."""
        from smartbroker_plus_sdk._auth._credential_prefs import (
            CredentialPreferencesStore,
        )

        fake_client = mock(SmartbrokerClient)
        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(fake_client)
        when(auth_cmd_mod).make_cached_client(...).thenReturn(fake_client)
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
            input="prod\ny\n\n",
        )

        assert result.exit_code == 0
        prefs_store = CredentialPreferencesStore(tmp_path)
        # base_url comes from resolve_environment(prod).api_base_url in standard mode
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
        from smartbroker_plus_sdk._auth._credential_prefs import (
            CredentialPreferencesStore,
        )

        auth_base = "https://sso.example.com/realms/myapp"
        fake_client = mock(SmartbrokerClient)
        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(fake_client)
        when(auth_cmd_mod).make_cached_client(...).thenReturn(fake_client)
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
            input="y\n\n",  # consent, then skip alias (empty Enter)
        )

        assert result.exit_code == 0
        prefs_store = CredentialPreferencesStore(tmp_path)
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
        when(auth_cmd_mod).make_cached_client(...).thenReturn(fake_client)
        when(auth_cmd_mod).wait_for_authorization_code(...).thenReturn("test-code")
        when(fake_client).exchange_authorization_code(...).thenReturn(_fake_token())

        result = runner.invoke(
            app,
            self._base_args(tmp_path),
            input="y\n\n",
        )

        assert result.exit_code == 0
        assert "tokens.json" in result.output

    def test_login_aborts_when_consent_declined(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        """Login exits 1 and writes nothing when consent is declined."""
        from smartbroker_plus_sdk._auth._credential_prefs import (
            CredentialPreferencesStore,
        )

        fake_client = mock(SmartbrokerClient)
        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(fake_client)
        when(auth_cmd_mod).make_cached_client(...).thenReturn(fake_client)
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
        assert ActiveCredentialStore(tmp_path).load() is None
        assert CredentialPreferencesStore(tmp_path).load(_ACCOUNT_KEY) is None

    def test_relogin_skips_consent_prompt(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        """Re-login (cache already present) does not show consent prompt."""
        _setup_cache(tmp_path)
        fake_client = mock(SmartbrokerClient)
        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(fake_client)
        when(auth_cmd_mod).make_cached_client(...).thenReturn(fake_client)
        when(auth_cmd_mod).wait_for_authorization_code(...).thenReturn("test-code")
        when(fake_client).exchange_authorization_code(...).thenReturn(_fake_token())

        result = runner.invoke(
            app,
            self._base_args(tmp_path),
            input="\n",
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
        when(auth_cmd_mod).make_cached_client(...).thenReturn(fake_client)
        when(auth_cmd_mod).wait_for_authorization_code(...).thenReturn("test-code")
        when(fake_client).exchange_authorization_code(...).thenReturn(_fake_token())

        result = runner.invoke(app, self._base_args(tmp_path), input="y\n\n")

        assert result.exit_code == 0
        cache = FileTokenCache(tmp_path)
        assert cache.load(_ACCOUNT_KEY) is not None


class TestAuthList:
    def test_list_shows_star_prefix_for_active_credential(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        """Active account is prefixed with '* '; others with '  '."""
        from smartbroker_plus_sdk import ActiveCredential
        from smartbroker_plus_sdk import ActiveCredentialStore

        second_key = "http://other.example.com|other-client"
        cache = FileTokenCache(tmp_path)
        cache.save(_ACCOUNT_KEY, _fresh_token())
        cache.save(second_key, _fresh_token())

        store = ActiveCredentialStore(tmp_path)
        store.save(ActiveCredential(base_url=_BASE_URL, client_id=_CLIENT_ID))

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

    def test_list_shows_alias_for_custom_account(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        """auth list shows alias when set for custom account."""
        from smartbroker_plus_sdk._auth._credential_prefs import (
            CredentialPreferences,
            CredentialPreferencesStore,
        )

        auth_base = "https://sso.example.com/realms/myapp"
        cache = FileTokenCache(tmp_path)
        cache.save(_ACCOUNT_KEY, _fresh_token())
        prefs_store = CredentialPreferencesStore(tmp_path)
        prefs_store.save(
            _ACCOUNT_KEY,
            CredentialPreferences(
                schema_version=1,
                environment=None,
                auth_base_override=auth_base,
                alias="My Broker",
            ),
        )

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "list"],
        )

        assert result.exit_code == 0
        assert "My Broker" in result.output

    def test_list_shows_backfilled_alias_for_custom_account_without_alias(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        """auth list shows the alias lazy migration backfilled onto a legacy row.

        The row is persisted with ``alias=None``; reading it migrates it to
        the alias derived from the cache key's base URL. Listing the
        pre-migration hostname would name something ``auth use`` cannot
        resolve.
        """
        from smartbroker_plus_sdk._auth._credential_prefs import (
            CredentialPreferences,
            CredentialPreferencesStore,
        )

        auth_base = "https://sso.example.com/realms/myapp"
        cache = FileTokenCache(tmp_path)
        cache.save(_ACCOUNT_KEY, _fresh_token())
        prefs_store = CredentialPreferencesStore(tmp_path)
        prefs_store.save(
            _ACCOUNT_KEY,
            CredentialPreferences(
                schema_version=1,
                environment=None,
                auth_base_override=auth_base,
                alias=None,
            ),
        )

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "list"],
        )

        assert result.exit_code == 0
        assert "api.example.com" in result.output


class TestAuthLoginPicker:
    def _setup_one_account(self, tmp_path: Path, *, active: bool = True) -> None:
        from smartbroker_plus_sdk._auth._credential_prefs import (
            CredentialPreferences,
            CredentialPreferencesStore,
        )

        cache = FileTokenCache(tmp_path)
        cache.save(_ACCOUNT_KEY, _fresh_token())
        prefs_store = CredentialPreferencesStore(tmp_path)
        prefs_store.save(
            _ACCOUNT_KEY,
            CredentialPreferences(
                schema_version=1,
                environment=None,
                auth_base_override="https://auth.example.com/realms/myapp",
                alias=None,
            ),
        )
        if active:
            store = ActiveCredentialStore(tmp_path)
            store.save(ActiveCredential(base_url=_BASE_URL, client_id=_CLIENT_ID))

    def _setup_sand_account(self, tmp_path: Path) -> str:
        from smartbroker_plus_sdk._auth._credential_prefs import (
            CredentialPreferences,
            CredentialPreferencesStore,
        )
        from smartbroker_plus_sdk import (
            Environment,
            resolve_environment,
        )

        sand_base = resolve_environment(Environment.SAND).api_base_url
        sand_client = "sand-client"
        key = f"{sand_base}|{sand_client}"
        cache = FileTokenCache(tmp_path)
        cache.save(key, _fresh_token())
        prefs_store = CredentialPreferencesStore(tmp_path)
        prefs_store.save(
            key,
            CredentialPreferences(
                schema_version=1, environment="sand", auth_base_override=None
            ),
        )
        store = ActiveCredentialStore(tmp_path)
        store.save(ActiveCredential(base_url=sand_base, client_id=sand_client))
        return key

    def test_picker_shown_with_heading_and_add_new_when_accounts_cached(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        """≥1 cached accounts → displays 'Accounts:' heading, numbered entries, 'Add new'."""
        self._setup_one_account(tmp_path)
        fake_client = mock(SmartbrokerClient)
        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(fake_client)
        when(auth_cmd_mod).make_cached_client(...).thenReturn(fake_client)
        when(auth_cmd_mod).wait_for_authorization_code(...).thenReturn("code")
        when(fake_client).exchange_authorization_code(...).thenReturn(_fake_token())

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "login"],
            # pick Add new (entry 2), then consent to store
            input="2\ny\n",
        )

        assert "Accounts:" in result.output
        assert "[1]" in result.output
        assert "[2] Add new" in result.output

    def test_picker_shows_active_marker_on_active_credential(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        """Active account is prefixed with * in picker."""
        self._setup_one_account(tmp_path, active=True)
        fake_client = mock(SmartbrokerClient)
        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(fake_client)
        when(auth_cmd_mod).make_cached_client(...).thenReturn(fake_client)
        when(auth_cmd_mod).wait_for_authorization_code(...).thenReturn("code")
        when(fake_client).exchange_authorization_code(...).thenReturn(_fake_token())

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "login"],
            input="2\ny\n",
        )

        assert "* " in result.output

    def test_zero_cached_accounts_skips_picker_enters_onboarding(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        """0 cached accounts → no picker, goes to standard onboarding."""
        fake_client = mock(SmartbrokerClient)
        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(fake_client)
        when(auth_cmd_mod).make_cached_client(...).thenReturn(fake_client)
        when(auth_cmd_mod).wait_for_authorization_code(...).thenReturn("code")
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
            # no accounts cached → onboarding: env prompt, consent, alias
            input="prod\ny\n\n",
        )

        assert result.exit_code == 0
        assert "Accounts:" not in result.output

    def test_picker_activates_existing_account_without_pkce_when_tokens_valid(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        """Selecting existing account activates without PKCE when tokens valid."""
        self._setup_one_account(tmp_path, active=False)

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "login"],
            input="1\n",  # select account 1
        )

        assert result.exit_code == 0
        active = ActiveCredentialStore(tmp_path).load()
        assert active is not None
        assert active.client_id == _CLIENT_ID

    def test_picker_activates_silently_when_token_stale_but_refresh_succeeds(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        """US8: expired token + successful refresh → silent activation, no PKCE."""
        from smartbroker_plus_sdk._auth._credential_prefs import (
            CredentialPreferences,
            CredentialPreferencesStore,
        )

        expired_token = CachedToken(
            access_token="old",
            refresh_token="old-refresh",
            expires_at=time.time() - 3600,
            client_secret=_CLIENT_SECRET,
        )
        cache = FileTokenCache(tmp_path)
        cache.save(_ACCOUNT_KEY, expired_token)
        prefs_store = CredentialPreferencesStore(tmp_path)
        prefs_store.save(
            _ACCOUNT_KEY,
            CredentialPreferences(
                schema_version=1,
                environment=None,
                auth_base_override="https://auth.example.com/realms/myapp",
                alias=None,
            ),
        )

        fake_client = mock(SmartbrokerClient)
        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(fake_client)
        when(auth_cmd_mod).make_cached_client(...).thenReturn(fake_client)
        when(fake_client).set_credentials(...).thenReturn(None)
        when(fake_client).refresh_access_token().thenReturn(_fake_token())

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "login"],
            input="1\n",
        )

        assert result.exit_code == 0
        active = ActiveCredentialStore(tmp_path).load()
        assert active is not None
        assert active.client_id == _CLIENT_ID
        verify(auth_cmd_mod, times=0).wait_for_authorization_code(...)

    def test_picker_triggers_pkce_silently_when_refresh_fails(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        """Selecting existing account triggers PKCE when token refresh fails."""
        from smartbroker_plus_sdk._auth._credential_prefs import (
            CredentialPreferences,
            CredentialPreferencesStore,
        )

        expired_token = CachedToken(
            access_token="old",
            refresh_token="old-refresh",
            expires_at=time.time() - 3600,
            client_secret=_CLIENT_SECRET,
        )
        cache = FileTokenCache(tmp_path)
        cache.save(_ACCOUNT_KEY, expired_token)
        prefs_store = CredentialPreferencesStore(tmp_path)
        prefs_store.save(
            _ACCOUNT_KEY,
            CredentialPreferences(
                schema_version=1,
                environment=None,
                auth_base_override="https://auth.example.com/realms/myapp",
                alias=None,
            ),
        )

        fake_client = mock(SmartbrokerClient)
        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(fake_client)
        when(auth_cmd_mod).make_cached_client(...).thenReturn(fake_client)
        when(fake_client).set_credentials(...).thenReturn(None)
        when(fake_client).refresh_access_token().thenRaise(Exception("refresh failed"))
        when(auth_cmd_mod).wait_for_authorization_code(...).thenReturn("code")
        when(fake_client).exchange_authorization_code(...).thenReturn(_fake_token())

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "login"],
            input="1\n",
        )

        assert result.exit_code == 0

    def test_add_new_then_sand_redirects_to_existing_sand_account(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        """US3: interactive 'Add new → sand' redirects to the existing sand entry."""
        self._setup_sand_account(tmp_path)

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "login"],
            input="2\nsand\n",  # Add new, then choose sand env
        )

        assert result.exit_code == 0
        assert "sand already configured" in result.output
        active = ActiveCredentialStore(tmp_path).load()
        assert active is not None
        assert active.client_id == "sand-client"

    def test_env_sand_with_existing_sand_account_activates_and_prints_message(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        """auth login --env sand with existing sand account activates and prints redirect message."""
        self._setup_sand_account(tmp_path)

        result = runner.invoke(
            app,
            ["--cache-dir", str(tmp_path), "auth", "login", "--env", "sand"],
        )

        assert result.exit_code == 0
        assert "sand already configured" in result.output

    def test_env_flag_with_new_client_id_for_existing_env_prompts_replace(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        """flags with new client_id for existing env → replace prompt; default N aborts."""
        from smartbroker_plus_sdk import (
            Environment,
            resolve_environment,
        )

        self._setup_sand_account(tmp_path)
        sand_base = resolve_environment(Environment.SAND).api_base_url

        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "--base-url",
                sand_base,
                "--client-id",
                "different-client",
                "--client-secret",
                _CLIENT_SECRET,
                "auth",
                "login",
                "--env",
                "sand",
            ],
            input="N\n",  # decline replace
        )

        assert result.exit_code != 0
        assert "Replace credentials" in result.output
        assert "Aborted" in result.output

    def test_env_flag_with_new_client_id_replace_yes_proceeds(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        """replace Y → proceeds with PKCE for the new account."""
        from smartbroker_plus_sdk import (
            Environment,
            resolve_environment,
        )

        self._setup_sand_account(tmp_path)
        sand_base = resolve_environment(Environment.SAND).api_base_url

        fake_client = mock(SmartbrokerClient)
        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(fake_client)
        when(auth_cmd_mod).make_cached_client(...).thenReturn(fake_client)
        when(auth_cmd_mod).wait_for_authorization_code(...).thenReturn("code")
        when(fake_client).exchange_authorization_code(...).thenReturn(_fake_token())

        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "--base-url",
                sand_base,
                "--client-id",
                "different-client",
                "--client-secret",
                _CLIENT_SECRET,
                "auth",
                "login",
                "--env",
                "sand",
            ],
            input="y\ny\n\n",  # confirm replace, consent, accept default alias
        )

        assert result.exit_code == 0

    def test_add_new_custom_account_prompts_alias_and_stores_it(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        """Add new + custom account creation prompts alias; stores it in prefs."""
        from smartbroker_plus_sdk._auth._credential_prefs import (
            CredentialPreferencesStore,
        )

        auth_base = "https://sso.example.com/realms/myapp"
        fake_client = mock(SmartbrokerClient)
        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(fake_client)
        when(auth_cmd_mod).make_cached_client(...).thenReturn(fake_client)
        when(auth_cmd_mod).wait_for_authorization_code(...).thenReturn("code")
        when(fake_client).exchange_authorization_code(...).thenReturn(_fake_token())

        result = runner.invoke(
            app,
            [
                "--cache-dir",
                str(tmp_path),
                "--auth-base-url",
                auth_base,
                "--base-url",
                _BASE_URL,
                "--client-id",
                _CLIENT_ID,
                "--client-secret",
                _CLIENT_SECRET,
                "auth",
                "login",
            ],
            input="y\nmy-label\n",  # consent first, then alias label
        )

        assert result.exit_code == 0
        assert "Alias" in result.output
        prefs_store = CredentialPreferencesStore(tmp_path)
        pref = prefs_store.load(_ACCOUNT_KEY)
        assert pref is not None
        assert pref.alias == "my-label"

    def test_credential_entry_not_exported_from_public_surface(self) -> None:
        """CredentialEntry not in smartbroker_plus_sdk public namespace."""
        import smartbroker_plus_sdk

        assert not hasattr(smartbroker_plus_sdk, "CredentialEntry")


_AUTH_USE_ZERO_MSG = "No credentials to switch to. Run 'sbplus auth login' first."


class TestCliAuthUseEmptyCache:
    """sbplus auth use against an empty cache exits with status 2 and prints
    the auth-use remediation message."""

    def test_empty_cache_exit_2(self, runner: Any, tmp_path: Path) -> None:
        result = runner.invoke(
            app, ["--cache-dir", str(tmp_path), "auth", "use", "any-key"]
        )
        assert result.exit_code == 2
        assert _AUTH_USE_ZERO_MSG in result.output


class TestCliAuthUseAccountsNoActivePointer:
    """sbplus auth use <alias> succeeds when the cache has credentials but no
    active pointer — the gate must not block this valid state."""

    def test_selects_credential_without_active_pointer(
        self, runner: Any, tmp_path: Path
    ) -> None:
        from smartbroker_plus_sdk._auth._credential_prefs import (
            CredentialPreferences,
            CredentialPreferencesStore,
        )

        cache = FileTokenCache(tmp_path)
        cache.save(_ACCOUNT_KEY, _fresh_token())
        CredentialPreferencesStore(tmp_path).save(
            _ACCOUNT_KEY,
            CredentialPreferences(
                schema_version=1,
                environment=None,
                auth_base_override="https://auth.example.com",
                alias="my-cred",
            ),
        )

        result = runner.invoke(
            app, ["--cache-dir", str(tmp_path), "auth", "use", "my-cred"]
        )
        assert result.exit_code == 0
        store = ActiveCredentialStore(tmp_path)
        assert store.load() is not None


class TestStoredEndpointsRaisesCliConfigurationError:
    """``stored_endpoints`` raises ``CliConfigurationError`` when an entry
    has neither ``environment`` nor ``auth_base_override`` set."""

    def _entry_without_config(self) -> CredentialEntry:
        return CredentialEntry(
            cache_key=_ACCOUNT_KEY,
            base_url=_BASE_URL,
            client_id=_CLIENT_ID,
            alias=None,
            environment=None,
            auth_base_override=None,
            is_active=False,
        )

    def test_raises_cli_configuration_error(self) -> None:
        with pytest.raises(CliConfigurationError) as excinfo:
            stored_endpoints(self._entry_without_config())
        assert "No authorization server is stored for this credential" in str(
            excinfo.value
        )


class TestLoginRedirectUriDefaults:
    """The redirect URI a login advertises comes from the resolved environment,
    unless the caller states one explicitly."""

    def _args(self, tmp_path: Path, environment: str) -> list[str]:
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
            environment,
        ]

    def _advertised_redirect_uri(self, runner: Any, args: list[str]) -> str:
        fake_client = mock(SmartbrokerClient)
        captured: dict[str, object] = {}

        def capture(**kwargs: object) -> str:
            captured.update(kwargs)
            return "test-code"

        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(fake_client)
        when(auth_cmd_mod).make_cached_client(...).thenReturn(fake_client)
        when(auth_cmd_mod).wait_for_authorization_code(...).thenAnswer(capture)
        when(fake_client).exchange_authorization_code(...).thenReturn(_fake_token())

        result = runner.invoke(app, args, input="y\n\n")

        assert result.exit_code == 0
        return str(captured["redirect_uri"])

    def test_a_production_login_defaults_to_the_registered_production_loopback(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        # Given a production login with no redirect URI stated
        args = self._args(tmp_path, "prod")

        # When the browser flow is reached
        advertised = self._advertised_redirect_uri(runner, args)

        # Then production's own loopback is advertised
        assert advertised == "http://127.0.0.1:9442/reachme"

    def test_a_sandbox_login_still_defaults_to_the_sandbox_loopback(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        # Given a sandbox login with no redirect URI stated
        args = self._args(tmp_path, "sand")

        # When the browser flow is reached
        advertised = self._advertised_redirect_uri(runner, args)

        # Then the sandbox loopback is unchanged
        assert advertised == "http://127.0.0.1:8765/callback"

    def test_an_explicit_redirect_uri_outranks_the_environment_default(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        # Given a production login that states its own redirect URI
        args = ["--redirect-uri", "http://127.0.0.1:5555/elsewhere"]
        args.extend(self._args(tmp_path, "prod"))

        # When the browser flow is reached
        advertised = self._advertised_redirect_uri(runner, args)

        # Then the stated URI wins over production's default
        assert advertised == "http://127.0.0.1:5555/elsewhere"

    def test_the_redirect_uri_environment_variable_outranks_the_default(
        self,
        runner: Any,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # Given a production login with the redirect URI set in the environment
        args = self._args(tmp_path, "prod")
        monkeypatch.setenv("SMARTBROKER_REDIRECT_URI", "http://127.0.0.1:6666/from-env")

        # When the browser flow is reached
        advertised = self._advertised_redirect_uri(runner, args)

        # Then the environment-supplied URI wins over production's default
        assert advertised == "http://127.0.0.1:6666/from-env"
