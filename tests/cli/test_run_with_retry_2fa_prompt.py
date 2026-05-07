"""Tests for 2FA interactive recovery in _run_with_retry."""

from contextlib import contextmanager
from typing import Any, Generator

import typer
from mockito import when as mwhen

import smartbroker_plus_sdk._cli._client_factory as client_factory_mod
import smartbroker_plus_sdk._cli._error_handler as error_handler_mod
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._error_handler import cli_error_handler
from smartbroker_plus_sdk._cli._output_format import OutputFormat
from smartbroker_plus_sdk._exceptions import (
    TwoFactorAuthFailedError,
    TwoFactorTokenExpiredError,
)


@contextmanager
def _fake_tty(is_tty: bool) -> Generator[None, None, None]:
    mwhen(error_handler_mod)._stdin_is_tty().thenReturn(is_tty)
    yield


_CMD_NAME = "run"


def _make_2fa_app(
    first_exc: Exception,
    second_exc: Exception | None = None,
    non_interactive: bool = False,
) -> typer.Typer:
    call_count = {"n": 0}
    app = typer.Typer()

    def setup(ctx: typer.Context) -> None:  # noqa: WPS441
        ctx.obj = CliContext(
            non_interactive=non_interactive, output_format=OutputFormat.TABLE
        )

    def cmd(ctx: typer.Context) -> None:  # noqa: WPS441
        call_count["n"] += 1
        if call_count["n"] == 1:
            raise first_exc
        if second_exc is not None:
            raise second_exc

    app.callback()(setup)
    app.command(name=_CMD_NAME)(cli_error_handler(cmd))
    return app


class TestTtyConfirmRetries:
    """AC1 — interactive confirm path retries once and exits 0."""

    def test_auth_failed_confirm_retries_and_exits_zero(self, runner: Any) -> None:
        mwhen(client_factory_mod).get_active_session().thenReturn(None)
        mwhen(client_factory_mod).persist_tokens(...).thenReturn(None)

        app = _make_2fa_app(TwoFactorAuthFailedError("failed"))
        with _fake_tty(True):
            result = runner.invoke(app, [_CMD_NAME], input="y\n")

        assert result.exit_code == 0

    def test_expired_confirm_retries_and_exits_zero(self, runner: Any) -> None:
        mwhen(client_factory_mod).get_active_session().thenReturn(None)
        mwhen(client_factory_mod).persist_tokens(...).thenReturn(None)

        app = _make_2fa_app(TwoFactorTokenExpiredError("expired"))
        with _fake_tty(True):
            result = runner.invoke(app, [_CMD_NAME], input="y\n")

        assert result.exit_code == 0

    def test_tty_decline_exits_6_without_retry(self, runner: Any) -> None:
        mwhen(client_factory_mod).get_active_session().thenReturn(None)
        mwhen(client_factory_mod).persist_tokens(...).thenReturn(None)

        app = _make_2fa_app(TwoFactorAuthFailedError("failed"))
        with _fake_tty(True):
            result = runner.invoke(app, [_CMD_NAME], input="n\n")

        assert result.exit_code == 6


class TestNonInteractiveFailFast:
    """AC2 — non-TTY or --non-interactive exits non-zero with actionable message."""

    def test_non_interactive_exits_6_with_actionable_message(self, runner: Any) -> None:
        mwhen(client_factory_mod).get_active_session().thenReturn(None)
        mwhen(client_factory_mod).persist_tokens(...).thenReturn(None)

        app = _make_2fa_app(TwoFactorAuthFailedError("failed"), non_interactive=True)
        with _fake_tty(True):
            result = runner.invoke(app, [_CMD_NAME])

        assert result.exit_code == 6
        assert "sbplus auth 2fa create" in result.output

    def test_no_tty_exits_6_with_actionable_message(self, runner: Any) -> None:
        mwhen(client_factory_mod).get_active_session().thenReturn(None)
        mwhen(client_factory_mod).persist_tokens(...).thenReturn(None)

        app = _make_2fa_app(TwoFactorTokenExpiredError("expired"))
        with _fake_tty(False):
            result = runner.invoke(app, [_CMD_NAME])

        assert result.exit_code == 6
        assert "sbplus auth 2fa create" in result.output


class TestRetryBudgetOne:
    """AC3 — second 2FA failure after retry exits non-zero without re-prompting."""

    def test_second_failure_exits_6_without_second_prompt(self, runner: Any) -> None:
        mwhen(client_factory_mod).get_active_session().thenReturn(None)
        mwhen(client_factory_mod).persist_tokens(...).thenReturn(None)

        app = _make_2fa_app(
            TwoFactorAuthFailedError("failed"),
            second_exc=TwoFactorAuthFailedError("still failed"),
        )
        with _fake_tty(True):
            result = runner.invoke(app, [_CMD_NAME], input="y\n")

        assert result.exit_code == 6
