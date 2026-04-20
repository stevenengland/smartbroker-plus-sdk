"""Tests for the CLI error handler."""

from typing import Any

import typer

from smartbroker_plus_api._cli._error_handler import cli_error_handler
from smartbroker_plus_api._exceptions import (
    AuthenticationError,
    AuthorizationError,
    NotFoundError,
    RetryExhaustedError,
    ServerError,
    SmartbrokerApiError,
    TwoFactorError,
    ValidationError,
)

_test_app = typer.Typer()


@_test_app.command(name="authenticationerror")
@cli_error_handler
def raise_auth_err(ctx: typer.Context) -> None:
    raise AuthenticationError("bad creds")


@_test_app.command(name="authorizationerror")
@cli_error_handler
def raise_authz_err(ctx: typer.Context) -> None:
    raise AuthorizationError("forbidden")


@_test_app.command(name="notfounderror")
@cli_error_handler
def raise_notfound_err(ctx: typer.Context) -> None:
    raise NotFoundError("not found")


@_test_app.command(name="validationerror")
@cli_error_handler
def raise_validation_err(ctx: typer.Context) -> None:
    raise ValidationError("invalid")


@_test_app.command(name="servererror")
@cli_error_handler
def raise_server_err(ctx: typer.Context) -> None:
    raise ServerError("server error")


@_test_app.command(name="twofactorerror")
@cli_error_handler
def raise_twofa_err(ctx: typer.Context) -> None:
    raise TwoFactorError("2fa failed")


@_test_app.command(name="retryexhaustederror")
@cli_error_handler
def raise_retry_err(ctx: typer.Context) -> None:
    raise RetryExhaustedError("retries")


@_test_app.command(name="smartbrokerapierror")
@cli_error_handler
def raise_generic_err(ctx: typer.Context) -> None:
    raise SmartbrokerApiError("generic")


@_test_app.command(name="keyboardinterrupt")
@cli_error_handler
def raise_kb_err(ctx: typer.Context) -> None:
    raise KeyboardInterrupt()


def test_authentication_error_exit_2(runner: Any) -> None:
    res = runner.invoke(_test_app, ["authenticationerror"])
    assert res.exit_code == 2
    assert "Authentication" in res.output or "bad creds" in res.output


def test_authorization_error_exit_2(runner: Any) -> None:
    res = runner.invoke(_test_app, ["authorizationerror"])
    assert res.exit_code == 2


def test_not_found_error_exit_3(runner: Any) -> None:
    res = runner.invoke(_test_app, ["notfounderror"])
    assert res.exit_code == 3


def test_validation_error_exit_4(runner: Any) -> None:
    res = runner.invoke(_test_app, ["validationerror"])
    assert res.exit_code == 4


def test_server_error_exit_5(runner: Any) -> None:
    res = runner.invoke(_test_app, ["servererror"])
    assert res.exit_code == 5


def test_two_factor_error_exit_6(runner: Any) -> None:
    res = runner.invoke(_test_app, ["twofactorerror"])
    assert res.exit_code == 6


def test_retry_exhausted_error_exit_7(runner: Any) -> None:
    res = runner.invoke(_test_app, ["retryexhaustederror"])
    assert res.exit_code == 7


def test_generic_api_error_exit_1(runner: Any) -> None:
    res = runner.invoke(_test_app, ["smartbrokerapierror"])
    assert res.exit_code == 1


def test_keyboard_interrupt_exit_130(runner: Any) -> None:
    res = runner.invoke(_test_app, ["keyboardinterrupt"])
    assert res.exit_code == 130


# --- Token persistence ---

import time
from pathlib import Path

import smartbroker_plus_api._cli._client_factory as client_factory_mod
from mockito import verify as mv
from mockito import when as mwhen
from smartbroker_plus_api._auth._active_account._active_account import ActiveAccount
from smartbroker_plus_api._auth._active_account._active_account_store import (
    ActiveAccountStore,
)
from smartbroker_plus_api._auth._token_cache._cached_token import CachedToken
from smartbroker_plus_api._auth._token_cache._file_token_cache import FileTokenCache
from smartbroker_plus_api._cli._context import CliContext
from smartbroker_plus_api._cli._output_format import OutputFormat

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
