"""Unit tests for require_active_account() and require_any_account() gate functions."""

import time
from pathlib import Path
from typing import Any

import pytest
from mockito import unstub, when

from smartbroker_plus_sdk._auth._active_account._active_account import ActiveAccount
from smartbroker_plus_sdk._auth._active_account._active_account_store import (
    ActiveAccountStore,
)
from smartbroker_plus_sdk._auth._token_cache._cached_token import CachedToken
from smartbroker_plus_sdk._auth._token_cache._file_token_cache import FileTokenCache
from smartbroker_plus_sdk._cli._account_gate import (
    require_active_account,
    require_any_account,
)
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._not_configured_error import NotConfiguredError

import smartbroker_plus_sdk._cli._account_gate as gate_mod

_ZERO_MSG = "No account configured. Run 'sbplus auth login' to get started."
_INACTIVE_MSG = "No active account. Run 'sbplus auth use <client_id>' to select one."
_BASE_URL = "http://api.example.com"
_CLIENT_ID = "test-client"


class TestRequireActiveAccountZeroAccount:
    """raises NotConfiguredError with zero-account message when both
    the active-account store and the multi-account cache are empty."""

    def test_raises_zero_account_message(self, tmp_path: Path) -> None:
        ctx = CliContext(cache_dir=str(tmp_path))
        store = ActiveAccountStore(tmp_path)
        cache = FileTokenCache(tmp_path)

        when(gate_mod).build_active_store(ctx).thenReturn(store)
        when(gate_mod).build_file_cache(ctx).thenReturn(cache)

        with pytest.raises(NotConfiguredError) as exc_info:
            require_active_account(ctx)
        assert exc_info.value.message == _ZERO_MSG


class TestRequireActiveAccountInactiveAccount:
    """raises NotConfiguredError with inactive-account message when
    the multi-account cache is non-empty but no active pointer is set."""

    def test_raises_inactive_account_message(self, tmp_path: Path) -> None:
        ctx = CliContext(cache_dir=str(tmp_path))
        store = ActiveAccountStore(tmp_path)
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

        when(gate_mod).build_active_store(ctx).thenReturn(store)
        when(gate_mod).build_file_cache(ctx).thenReturn(cache)

        with pytest.raises(NotConfiguredError) as exc_info:
            require_active_account(ctx)
        assert exc_info.value.message == _INACTIVE_MSG


class TestRequireActiveAccountActiveSet:
    """returns without raising when an active account is set."""

    def test_returns_silently_when_active_set(self, tmp_path: Path) -> None:
        ctx = CliContext(cache_dir=str(tmp_path))
        store = ActiveAccountStore(tmp_path)
        cache = FileTokenCache(tmp_path)

        store.save(ActiveAccount(base_url=_BASE_URL, client_id=_CLIENT_ID))

        when(gate_mod).build_active_store(ctx).thenReturn(store)
        when(gate_mod).build_file_cache(ctx).thenReturn(cache)

        require_active_account(ctx)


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
        assert _ZERO_MSG in result.output


class TestCliPortfoliosListEmptyCache:
    """sbplus portfolios list against an empty cache exits with status 2
    and prints the zero-account remediation message to stderr; no prompt
    is emitted to stdin."""

    def test_zero_account_exit_2(self, runner: Any, tmp_path: Path) -> None:
        from smartbroker_plus_sdk._cli._app import app

        result = runner.invoke(
            app, ["--cache-dir", str(tmp_path), "portfolios", "list"]
        )
        assert result.exit_code == 2
        assert _ZERO_MSG in result.output


class TestCliAuth2faStatusEmptyCache:
    """sbplus auth 2fa status against an empty cache exits with status 2
    and prints the zero-account remediation message to stderr."""

    def test_zero_account_exit_2(self, runner: Any, tmp_path: Path) -> None:
        from smartbroker_plus_sdk._cli._app import app

        result = runner.invoke(
            app, ["--cache-dir", str(tmp_path), "auth", "2fa", "status"]
        )
        assert result.exit_code == 2
        assert _ZERO_MSG in result.output


class TestCliPortfoliosListInactiveAccount:
    """sbplus portfolios list against a cache that contains accounts but
    no active pointer exits with status 2 and prints the inactive-account
    remediation message referencing sbplus auth use <client_id>."""

    def test_inactive_account_exit_2(self, runner: Any, tmp_path: Path) -> None:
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
        assert _INACTIVE_MSG in result.output


class TestCliAuthLoginEmptyCache:
    """sbplus auth login against an empty cache bypasses the gate.

    auth login uses make_client_no_auth (not make_client), so
    require_active_account is never reached during the login flow.
    Verify that make_client() raises on empty cache while
    make_client_no_auth() does not invoke the gate.
    """

    def test_make_client_raises_on_empty_cache(self, tmp_path: Path) -> None:
        ctx = CliContext(cache_dir=str(tmp_path))
        with pytest.raises(NotConfiguredError):
            require_active_account(ctx)

    def test_make_client_no_auth_skips_gate(self, tmp_path: Path) -> None:
        import smartbroker_plus_sdk._cli._client_factory as factory_mod
        from smartbroker_plus_sdk._cli._account_resolver import ResolvedAccount

        account = ResolvedAccount(base_url=_BASE_URL, client_id=_CLIENT_ID)
        ctx = CliContext(
            base_url=_BASE_URL,
            client_id=_CLIENT_ID,
            environment="sand",
            cache_dir=str(tmp_path),
        )
        when(factory_mod).require_active_account(ctx).thenRaise(
            NotConfiguredError("should not be called")
        )
        try:
            factory_mod.make_client_no_auth(ctx, account)
        finally:
            unstub()


_AUTH_USE_ZERO_MSG = "No accounts to switch to. Run 'sbplus auth login' first."


class TestRequireAnyAccountEmptyCache:
    """require_any_account raises NotConfiguredError with the auth-use
    remediation message when the multi-account cache is empty."""

    def test_raises_auth_use_message(self, tmp_path: Path) -> None:
        ctx = CliContext(cache_dir=str(tmp_path))
        cache = FileTokenCache(tmp_path)

        when(gate_mod).build_file_cache(ctx).thenReturn(cache)

        with pytest.raises(NotConfiguredError) as exc_info:
            require_any_account(ctx)
        assert exc_info.value.message == _AUTH_USE_ZERO_MSG


class TestRequireAnyAccountNonEmptyCache:
    """require_any_account returns without raising when at least one
    account exists in the cache, regardless of whether an active pointer is set."""

    def test_returns_silently_with_account_no_active(self, tmp_path: Path) -> None:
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

        when(gate_mod).build_file_cache(ctx).thenReturn(cache)

        require_any_account(ctx)
