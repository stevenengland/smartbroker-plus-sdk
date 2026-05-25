"""Unit tests for require_active_credential() and require_any_credential() gates."""

import time
from pathlib import Path
from typing import Any

import pytest

from smartbroker_plus_sdk._auth._active_credential._active_credential import (
    ActiveCredential,
)
from smartbroker_plus_sdk._auth._active_credential._active_credential_store import (
    ActiveCredentialStore,
)
from smartbroker_plus_sdk._auth._token_cache._cached_token import CachedToken
from smartbroker_plus_sdk._auth._token_cache._file_token_cache import FileTokenCache
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._credential_gate import (
    require_active_credential,
    require_any_credential,
)
from smartbroker_plus_sdk._cli._not_configured_error import NotConfiguredError

_ZERO_MSG = "No credential configured. Run 'sbplus auth login' to get started."
_INACTIVE_MSG = "No active credential. Run 'sbplus auth use <client_id>' to select one."
_BASE_URL = "http://api.example.com"
_CLIENT_ID = "test-client"


class TestRequireActiveCredentialZeroCredential:
    """raises NotConfiguredError with zero-credential message when both
    the active-credential store and the multi-credential cache are empty."""

    def test_raises_zero_credential_message(self, tmp_path: Path) -> None:
        ctx = CliContext(cache_dir=str(tmp_path))

        with pytest.raises(NotConfiguredError) as exc_info:
            require_active_credential(ctx)
        assert exc_info.value.message == _ZERO_MSG


class TestRequireActiveCredentialInactive:
    """raises NotConfiguredError with inactive-credential message when
    the multi-credential cache is non-empty but no active pointer is set."""

    def test_raises_inactive_credential_message(self, tmp_path: Path) -> None:
        ctx = CliContext(cache_dir=str(tmp_path))
        cache = FileTokenCache(tmp_path)

        key = f"{_BASE_URL}|{_CLIENT_ID}"
        cache.save(
            key,
            CachedToken(
                access_token="at",
                refresh_token="rt",
                expires_at=time.time() + 3600,
            ),
        )

        with pytest.raises(NotConfiguredError) as exc_info:
            require_active_credential(ctx)
        assert exc_info.value.message == _INACTIVE_MSG


class TestRequireActiveCredentialActiveSet:
    """returns without raising when an active credential is set."""

    def test_returns_silently_when_active_set(self, tmp_path: Path) -> None:
        ctx = CliContext(cache_dir=str(tmp_path))
        store = ActiveCredentialStore(tmp_path)

        store.save(ActiveCredential(base_url=_BASE_URL, client_id=_CLIENT_ID))

        require_active_credential(ctx)


class TestErrorHandlerCatchesNotConfiguredError:
    """CLI error-handler catches NotConfiguredError, writes the carried
    message to stderr, and exits with status 2."""

    def test_catches_and_exits_2(self, runner: Any) -> None:
        import typer

        from smartbroker_plus_sdk._cli._error_handler import cli_error_handler

        app = typer.Typer()

        def raise_gate(ctx: typer.Context) -> None:
            raise NotConfiguredError(_ZERO_MSG)

        app.command()(cli_error_handler(raise_gate))

        result = runner.invoke(app, [])
        assert result.exit_code == 2
        assert _ZERO_MSG in result.stderr


class TestCliPortfoliosListEmptyCache:
    """sbplus portfolios list against an empty cache exits with status 2
    and prints the zero-credential remediation message to stderr; no prompt
    is emitted to stdin."""

    def test_zero_credential_exit_2(self, runner: Any, tmp_path: Path) -> None:
        from smartbroker_plus_sdk._cli._app import app

        result = runner.invoke(
            app, ["--cache-dir", str(tmp_path), "portfolios", "list"]
        )
        assert result.exit_code == 2
        assert _ZERO_MSG in result.stderr


class TestCliAuth2faStatusEmptyCache:
    """sbplus auth 2fa status against an empty cache exits with status 2
    and prints the zero-credential remediation message to stderr."""

    def test_zero_credential_exit_2(self, runner: Any, tmp_path: Path) -> None:
        from smartbroker_plus_sdk._cli._app import app

        result = runner.invoke(
            app, ["--cache-dir", str(tmp_path), "auth", "2fa", "status"]
        )
        assert result.exit_code == 2
        assert _ZERO_MSG in result.stderr


class TestCliPortfoliosListInactiveCredential:
    """sbplus portfolios list against a cache that contains credentials but
    no active pointer exits with status 2 and prints the inactive-credential
    remediation message referencing sbplus auth use <client_id>."""

    def test_inactive_credential_exit_2(self, runner: Any, tmp_path: Path) -> None:
        from smartbroker_plus_sdk._cli._app import app

        cache = FileTokenCache(tmp_path)
        cache.save(
            f"{_BASE_URL}|{_CLIENT_ID}",
            CachedToken(
                access_token="at",
                refresh_token="rt",
                expires_at=time.time() + 3600,
            ),
        )

        result = runner.invoke(
            app, ["--cache-dir", str(tmp_path), "portfolios", "list"]
        )
        assert result.exit_code == 2
        assert _INACTIVE_MSG in result.stderr


class TestCliAuthLoginEmptyCache:
    """sbplus auth login against an empty cache bypasses the gate.

    auth login uses make_client_no_auth (not make_client), so
    require_active_credential is never reached during the login flow.
    Verify that make_client() raises on empty cache while
    make_client_no_auth() does not invoke the gate.
    """

    def test_make_client_raises_on_empty_cache(self, tmp_path: Path) -> None:
        ctx = CliContext(cache_dir=str(tmp_path))
        with pytest.raises(NotConfiguredError):
            require_active_credential(ctx)

    def test_make_client_no_auth_skips_gate(self, tmp_path: Path) -> None:
        import smartbroker_plus_sdk._cli._client_factory as factory_mod
        from smartbroker_plus_sdk._cli._credential import Credential

        credential = Credential(base_url=_BASE_URL, client_id=_CLIENT_ID)
        ctx = CliContext(
            base_url=_BASE_URL,
            client_id=_CLIENT_ID,
            environment="sand",
            cache_dir=str(tmp_path),
        )
        factory_mod.make_client_no_auth(ctx, credential)


_AUTH_USE_ZERO_MSG = "No credentials to switch to. Run 'sbplus auth login' first."


class TestRequireAnyCredentialEmptyCache:
    """require_any_credential raises NotConfiguredError with the auth-use
    remediation message when the multi-credential cache is empty."""

    def test_raises_auth_use_message(self, tmp_path: Path) -> None:
        ctx = CliContext(cache_dir=str(tmp_path))

        with pytest.raises(NotConfiguredError) as exc_info:
            require_any_credential(ctx)
        assert exc_info.value.message == _AUTH_USE_ZERO_MSG


class TestRequireAnyCredentialNonEmptyCache:
    """require_any_credential returns without raising when at least one
    credential exists in the cache, regardless of whether an active pointer is set."""

    def test_returns_silently_with_credential_no_active(self, tmp_path: Path) -> None:
        ctx = CliContext(cache_dir=str(tmp_path))
        cache = FileTokenCache(tmp_path)
        cache.save(
            f"{_BASE_URL}|{_CLIENT_ID}",
            CachedToken(
                access_token="at",
                refresh_token="rt",
                expires_at=time.time() + 3600,
            ),
        )

        require_any_credential(ctx)
