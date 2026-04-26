"""Unit tests for the _error_handler helper module."""

import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Generator

import pytest
import typer

import smartbroker_plus_sdk._cli._client_factory as client_factory_mod
import smartbroker_plus_sdk._cli._error_handler as error_handler_mod
from mockito import verify as mv
from mockito import when as mwhen
from smartbroker_plus_sdk._auth._active_account._active_account import ActiveAccount
from smartbroker_plus_sdk._auth._active_account._active_account_store import (
    ActiveAccountStore,
)
from smartbroker_plus_sdk._auth._token_cache._cached_token import CachedToken
from smartbroker_plus_sdk._auth._token_cache._file_token_cache import FileTokenCache
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._error_handler import cli_error_handler
from smartbroker_plus_sdk._cli._output_format import OutputFormat
from smartbroker_plus_sdk._exceptions import AuthenticationError, AuthorizationError
from smartbroker_plus_sdk._exceptions import NotFoundError, RefreshTokenExpiredError
from smartbroker_plus_sdk._exceptions import RetryExhaustedError, ServerError
from smartbroker_plus_sdk._exceptions import SmartbrokerApiError, TwoFactorError
from smartbroker_plus_sdk._exceptions import TwoFactorTokenExpiredError, ValidationError

_EXIT_CODE_CASES = [
    (AuthenticationError("bad creds"), 2),
    (AuthorizationError("forbidden"), 2),
    (NotFoundError("not found"), 3),
    (ValidationError("invalid"), 4),
    (ServerError("server error"), 5),
    (TwoFactorError("2fa failed"), 6),
    (RetryExhaustedError("retries"), 7),
    (SmartbrokerApiError("generic"), 1),
    (KeyboardInterrupt(), 130),
]


def _make_app_raising(exc: BaseException) -> typer.Typer:
    app = typer.Typer()

    def exc_cmd(_: typer.Context) -> None:  # noqa: WPS441
        raise exc

    app.command()(cli_error_handler(exc_cmd))
    return app


@pytest.mark.parametrize("exc,expected_code", _EXIT_CODE_CASES)
def test_exit_code_for_exception(
    runner: Any, exc: BaseException, expected_code: int
) -> None:
    result = runner.invoke(_make_app_raising(exc), [])
    assert result.exit_code == expected_code


# --- Token persistence ---

_BASE_URL = "http://api.example.com"
_CLIENT_ID = "persist-test-client"
_ACCOUNT_KEY = f"{_BASE_URL}|{_CLIENT_ID}"


def _fresh_token() -> CachedToken:
    return CachedToken(
        access_token="old_access",
        refresh_token="old_refresh",
        expires_at=time.time() + 3600,
    )


def _setup_persist_cache(cache_dir: Path) -> None:
    cache = FileTokenCache(cache_dir)
    cache.save(_ACCOUNT_KEY, _fresh_token())
    store = ActiveAccountStore(cache_dir)
    store.save(ActiveAccount(base_url=_BASE_URL, client_id=_CLIENT_ID))


class _PersistState:
    cache_dir: str = ""


_persist_state = _PersistState()
_persist_app = typer.Typer()


@_persist_app.callback()
def setup_persist_app(ctx: typer.Context) -> None:
    ctx.obj = CliContext(
        base_url=_BASE_URL,
        auth_base_url=_BASE_URL,
        client_id=_CLIENT_ID,
        cache_dir=_persist_state.cache_dir,
        output_format=OutputFormat.TABLE,
    )


@_persist_app.command(name="cmd-that-fails")
@cli_error_handler
def cmd_fail_after_client(ctx: typer.Context) -> None:
    cli_ctx: CliContext = ctx.obj
    client_factory_mod.make_client(cli_ctx)
    raise NotFoundError("not found")


@_persist_app.command(name="cmd-that-succeeds")
@cli_error_handler
def cmd_succeed_after_client(ctx: typer.Context) -> None:
    cli_ctx: CliContext = ctx.obj
    client_factory_mod.make_client(cli_ctx)


@contextmanager
def _fake_tty(is_tty: bool) -> Generator[None, None, None]:
    """Mock _stdin_is_tty() in the error_handler module to return *is_tty*."""
    mwhen(error_handler_mod)._stdin_is_tty().thenReturn(is_tty)
    yield


class TestAutoReloginRetry:
    """Tests for the single-retry auto-relogin paths in cli_error_handler."""

    def _make_retry_app(
        self,
        first_exc: Exception,
        second_exc: Exception | None = None,
    ) -> typer.Typer:
        """Build a Typer app whose command raises *first_exc* on the first call.

        If *second_exc* is provided, raises it on the second call; otherwise
        returns normally on the second call.
        """
        call_count = {"n": 0}
        app = typer.Typer()

        def cmd(_: typer.Context) -> None:  # noqa: WPS441
            call_count["n"] += 1
            if call_count["n"] == 1:
                raise first_exc
            if second_exc is not None:
                raise second_exc

        app.command()(cli_error_handler(cmd))
        return app

    def test_refresh_expiry_retries_and_succeeds(self, runner: Any) -> None:
        mwhen(error_handler_mod)._reauth_oauth().thenReturn(None)
        mwhen(client_factory_mod).get_active_session().thenReturn(None)
        mwhen(client_factory_mod).persist_tokens(...).thenReturn(None)

        app = self._make_retry_app(RefreshTokenExpiredError("expired"))
        with _fake_tty(True):
            result = runner.invoke(app, [])

        assert result.exit_code == 0
        mv(error_handler_mod, times=1)._reauth_oauth()

    def test_refresh_expiry_non_tty_exits(self, runner: Any) -> None:
        mwhen(client_factory_mod).get_active_session().thenReturn(None)
        mwhen(client_factory_mod).persist_tokens(...).thenReturn(None)

        app = self._make_retry_app(RefreshTokenExpiredError("expired"))
        with _fake_tty(False):
            result = runner.invoke(app, [])

        assert result.exit_code == 2

    def test_2fa_expiry_retries_and_succeeds(self, runner: Any) -> None:
        mwhen(client_factory_mod).get_active_session().thenReturn(None)
        mwhen(client_factory_mod).persist_tokens(...).thenReturn(None)

        app = self._make_retry_app(TwoFactorTokenExpiredError("2fa expired"))
        with _fake_tty(True):
            result = runner.invoke(app, [])

        assert result.exit_code == 0

    def test_2fa_expiry_second_failure_exits(self, runner: Any) -> None:
        mwhen(client_factory_mod).get_active_session().thenReturn(None)
        mwhen(client_factory_mod).persist_tokens(...).thenReturn(None)

        app = self._make_retry_app(
            TwoFactorTokenExpiredError("2fa expired"),
            TwoFactorTokenExpiredError("still expired"),
        )
        with _fake_tty(True):
            result = runner.invoke(app, [])

        assert result.exit_code == 6


class TestTokenPersistAfterCommand:
    def test_tokens_persisted_after_successful_command(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        _persist_state.cache_dir = str(tmp_path)
        _setup_persist_cache(tmp_path)
        mwhen(client_factory_mod).persist_tokens(...).thenReturn(None)

        runner.invoke(_persist_app, ["cmd-that-succeeds"])

        mv(client_factory_mod, times=1).persist_tokens(...)

    def test_tokens_persisted_after_failed_command(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        _persist_state.cache_dir = str(tmp_path)
        _setup_persist_cache(tmp_path)
        mwhen(client_factory_mod).persist_tokens(...).thenReturn(None)

        runner.invoke(_persist_app, ["cmd-that-fails"])

        mv(client_factory_mod, times=1).persist_tokens(...)
