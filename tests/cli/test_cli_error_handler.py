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
