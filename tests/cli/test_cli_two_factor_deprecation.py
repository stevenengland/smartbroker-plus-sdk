"""The 2FA CLI surface stands down once the vendor trigger fires.

Before the trigger every command behaves exactly as it always has. After
it, the commands and the ``--2fa-token`` option are still accepted — a
pipeline that names them keeps working — but they do no token or cache
work, say so on stderr, and exit zero.
"""

# Exercises internal source paths; retains internal imports per public-surface exception rule (see issue #45).

from typing import Any

import pytest
import typer
from mockito import verify, when

import smartbroker_plus_sdk._cli._auth_two_factor_cmd as two_fa_cmd_mod
import smartbroker_plus_sdk._cli._client_factory as client_factory_mod
import smartbroker_plus_sdk._cli._error_handler as error_handler_mod
import smartbroker_plus_sdk._cli._two_factor_resolver as resolver_mod
from smartbroker_plus_sdk import (
    TwoFactorAuthFailedError,
    TwoFactorTokenExpiredError,
)
from smartbroker_plus_sdk._cli._app import app
from smartbroker_plus_sdk._cli._error_handler import cli_error_handler
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._two_factor_resolver import resolve_two_factor_source
from smartbroker_plus_sdk._two_factor_migration import (  # private-import-allow: the release switch has no public spelling
    TWO_FACTOR_CLI_DEPRECATION,
)
from tests.cli._two_factor_stubs import (  # private-import-allow: test-suite-internal helper
    disable_two_factor,
)

_SUBCOMMANDS = ("create", "status", "refresh")
_REMOVAL_RELEASE = "1.0"


def _notice_head(notice: str) -> str:
    """The notice's first sentence, which survives console line wrapping."""
    return notice.split(":")[0]


class TestDeprecatedTwoFactorCommands:
    """``sbplus auth 2fa`` keeps its invocations but stops doing 2FA work."""

    @pytest.mark.parametrize("subcommand", _SUBCOMMANDS)
    def test_exits_zero_with_a_notice_on_stderr(
        self, runner: Any, subcommand: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        disable_two_factor(monkeypatch, two_fa_cmd_mod)

        result = runner.invoke(app, ["auth", "2fa", subcommand])

        assert result.exit_code == 0
        assert _notice_head(TWO_FACTOR_CLI_DEPRECATION) in result.stderr
        assert _REMOVAL_RELEASE in result.stderr

    @pytest.mark.parametrize("subcommand", _SUBCOMMANDS)
    def test_prints_nothing_on_stdout(
        self, runner: Any, subcommand: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        disable_two_factor(monkeypatch, two_fa_cmd_mod)

        result = runner.invoke(app, ["auth", "2fa", subcommand])

        assert result.stdout == ""

    @pytest.mark.parametrize("subcommand", _SUBCOMMANDS)
    def test_does_no_token_or_cache_work(
        self, runner: Any, subcommand: str, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        disable_two_factor(monkeypatch, two_fa_cmd_mod)
        when(two_fa_cmd_mod).make_client(...).thenRaise(
            AssertionError("built a client for a retired command")
        )

        assert runner.invoke(app, ["auth", "2fa", subcommand]).exit_code == 0

        verify(two_fa_cmd_mod, times=0).make_client(...)

    def test_create_still_accepts_its_wait_option(
        self, runner: Any, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        disable_two_factor(monkeypatch, two_fa_cmd_mod)

        result = runner.invoke(app, ["auth", "2fa", "create", "--wait", "5"])

        assert result.exit_code == 0
        assert _notice_head(TWO_FACTOR_CLI_DEPRECATION) in result.stderr


class TestExplicitTwoFactorTokenOption:
    """``--2fa-token`` survives the flip as an accepted, ignored option."""

    def test_is_ignored_and_announced_when_supplied(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        disable_two_factor(monkeypatch, resolver_mod)

        assert resolve_two_factor_source(CliContext(), override="tok-1") is None

        assert _notice_head(TWO_FACTOR_CLI_DEPRECATION) in capsys.readouterr().err

    def test_stays_silent_when_not_supplied(
        self, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
    ) -> None:
        disable_two_factor(monkeypatch, resolver_mod)

        assert resolve_two_factor_source(CliContext(), override=None) is None

        assert capsys.readouterr().err == ""


_TWO_FACTOR_FAILURES = (
    TwoFactorAuthFailedError("2FA rejected"),
    TwoFactorTokenExpiredError("2FA expired"),
)
_TWO_FACTOR_EXIT_CODE = 6


def _app_raising(failure: Exception) -> typer.Typer:
    """A one-command app whose body always fails the way a guarded call would."""
    failing = typer.Typer()

    def command(_: typer.Context) -> None:
        raise failure

    failing.command()(cli_error_handler(command))
    return failing


class TestTwoFactorFailureHandling:
    """A retired second factor cannot be re-acquired, so nothing is retried."""

    @pytest.mark.parametrize("failure", _TWO_FACTOR_FAILURES)
    def test_maps_straight_through_without_prompting(
        self, runner: Any, failure: Exception, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        disable_two_factor(monkeypatch, error_handler_mod)
        when(client_factory_mod).get_active_session().thenReturn(None)

        result = runner.invoke(_app_raising(failure), [], input="y\n")

        assert result.exit_code == _TWO_FACTOR_EXIT_CODE
        assert "Start a fresh 2FA flow?" not in result.output

    @pytest.mark.parametrize("failure", _TWO_FACTOR_FAILURES)
    def test_reacquires_no_token(
        self, runner: Any, failure: Exception, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        disable_two_factor(monkeypatch, error_handler_mod)
        when(client_factory_mod).get_active_session().thenReturn(None)
        when(error_handler_mod)._reacquire_two_factor().thenRaise(
            AssertionError("reached the retired token-service")
        )

        result = runner.invoke(_app_raising(failure), [], input="y\n")

        assert result.exit_code == _TWO_FACTOR_EXIT_CODE
        verify(error_handler_mod, times=0)._reacquire_two_factor()

    @pytest.mark.parametrize("failure", _TWO_FACTOR_FAILURES)
    def test_runs_the_command_body_exactly_once(
        self, runner: Any, failure: Exception, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        disable_two_factor(monkeypatch, error_handler_mod)
        when(client_factory_mod).get_active_session().thenReturn(None)
        attempts: list[None] = []

        failing = typer.Typer()

        def command(_: typer.Context) -> None:
            attempts.append(None)
            raise failure

        failing.command()(cli_error_handler(command))
        runner.invoke(failing, [], input="y\n")

        assert len(attempts) == 1
