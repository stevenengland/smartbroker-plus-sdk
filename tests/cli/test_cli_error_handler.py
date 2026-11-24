"""Unit tests for the _error_handler helper module."""

import dataclasses
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Generator, cast

import httpx
import pytest
import typer
from mockito import mock
from mockito import verify as mv
from mockito import when as mwhen
from rich.console import Console

import smartbroker_plus_sdk._cli._client_factory as client_factory_mod
import smartbroker_plus_sdk._cli._error_handler as error_handler_mod
import smartbroker_plus_sdk._cli._prompts as prompts_mod
from smartbroker_plus_sdk import SmartbrokerClient
from smartbroker_plus_sdk import ActiveCredential
from smartbroker_plus_sdk import ActiveCredentialStore
from smartbroker_plus_sdk._auth._oauth import build_authorize_url
from smartbroker_plus_sdk import CachedToken
from smartbroker_plus_sdk import FileTokenCache
from smartbroker_plus_sdk import TwoFactorClient
from smartbroker_plus_sdk._cli._credential import Credential
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._exceptions import CliConfigurationError
from smartbroker_plus_sdk._cli._not_configured_error import NotConfiguredError
from smartbroker_plus_sdk import (
    AuthEndpoints,
    Environment,
    resolve_custom_environment,
    resolve_environment,
)
from smartbroker_plus_sdk._cli._error_handler import cli_error_handler
from smartbroker_plus_sdk._cli._output_format import OutputFormat
from smartbroker_plus_sdk import TokenResponse
from smartbroker_plus_sdk._transport._http_transport import HttpTransport
from smartbroker_plus_sdk._transport._two_factor_guard import (
    TwoFactorGuardedHttpTransport,
)
from smartbroker_plus_sdk import exceptions as sdk_exc
from smartbroker_plus_sdk import SessionInvalidCause, SessionInvalidError
from smartbroker_plus_sdk import TwoFactorTokenExpiredError, ValidationError
from smartbroker_plus_sdk import ProblemDetail

_EXIT_CODE_CASES = [
    (sdk_exc.AuthenticationError("bad creds"), 2),
    (sdk_exc.AuthorizationError("forbidden"), 2),
    (sdk_exc.NotFoundError("not found"), 3),
    (ValidationError("invalid"), 4),
    (sdk_exc.ServerError("server error"), 5),
    (sdk_exc.TwoFactorError("2fa failed", cause=sdk_exc.TwoFactorCause.UNKNOWN), 6),
    (
        sdk_exc.RetryExhaustedError(
            "retries", last_error=sdk_exc.ServerError("server error")
        ),
        7,
    ),
    (sdk_exc.NetworkError("connect failed"), 8),
    (sdk_exc.ResponseParseError("unusable body", status_code=200), 9),
    (sdk_exc.PriceQueryFailedError("no live price"), 10),
    (sdk_exc.SmartbrokerApiError("generic"), 1),
    (KeyboardInterrupt(), 130),
]

_LABEL_CASES = [
    (sdk_exc.NetworkError("connect failed"), "Network Error"),
    (sdk_exc.PriceQueryFailedError("no live price"), "Price Query Failed"),
    (
        sdk_exc.ResponseParseError("unusable body", status_code=200),
        "Response Parse Error",
    ),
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


@pytest.mark.parametrize("exc,expected_label", _LABEL_CASES)
def test_transport_failure_renders_its_own_label(
    runner: Any, exc: BaseException, expected_label: str
) -> None:
    result = runner.invoke(_make_app_raising(exc), [])
    assert expected_label in result.output


class TestViolationsRendering:
    def _make_violation_error(self) -> sdk_exc.SmartbrokerApiError:
        problem = ProblemDetail(
            status=400,
            title="Request validation failed",
            properties={
                "violations": [
                    {"attribute": "isin", "message": "must not be blank"},
                    {"attribute": "units", "message": "must be positive"},
                ]
            },
        )
        return ValidationError(problem_detail=problem)

    def test_violations_rendered_by_default_without_verbose_flag(
        self, runner: Any
    ) -> None:
        exc = self._make_violation_error()
        result = runner.invoke(_make_app_raising(exc), [])

        assert "violations:" in result.output
        assert "isin: must not be blank" in result.output
        assert "units: must be positive" in result.output

    def test_no_violations_block_when_absent(self, runner: Any) -> None:
        exc = ValidationError(problem_detail=ProblemDetail(status=400, title="Bad"))
        result = runner.invoke(_make_app_raising(exc), [])

        assert "violations:" not in result.output


class TestMessageKeyRendering:
    def _keyed_rejection(self) -> sdk_exc.SmartbrokerApiError:
        problem = ProblemDetail(
            status=400,
            title="Request rejected",
            properties={"messageKey": "ORDER_LIMIT_EXCEEDED"},
        )
        return ValidationError(problem_detail=problem)

    def test_message_key_rendered_by_default_without_verbose_flag(
        self, runner: Any
    ) -> None:
        result = runner.invoke(_make_app_raising(self._keyed_rejection()), [])

        assert "message key: ORDER_LIMIT_EXCEEDED" in result.output

    def test_no_key_line_when_problem_detail_carries_no_key(self, runner: Any) -> None:
        exc = ValidationError(
            problem_detail=ProblemDetail(status=400, title="Request rejected")
        )
        result = runner.invoke(_make_app_raising(exc), [])

        assert "message key" not in result.output

    def test_keyed_and_keyless_rejections_render_differently(self, runner: Any) -> None:
        keyless = ValidationError(
            problem_detail=ProblemDetail(status=400, title="Request rejected")
        )
        keyed_output = runner.invoke(
            _make_app_raising(self._keyed_rejection()), []
        ).output
        keyless_output = runner.invoke(_make_app_raising(keyless), []).output

        assert keyed_output != keyless_output

    def test_message_key_rendered_for_a_keyed_not_found_error(
        self, runner: Any
    ) -> None:
        problem = ProblemDetail(
            status=404,
            title="Order not found",
            properties={"messageKey": "ORDER_UNKNOWN"},
        )
        exc = sdk_exc.NotFoundError(problem_detail=problem)
        result = runner.invoke(_make_app_raising(exc), [])

        assert "message key: ORDER_UNKNOWN" in result.output

    def test_message_key_markup_is_rendered_literally(self, runner: Any) -> None:
        problem = ProblemDetail(
            status=400,
            title="Request rejected",
            properties={"messageKey": "ORDER_[bold]REJECTED[/bold]"},
        )
        result = runner.invoke(
            _make_app_raising(ValidationError(problem_detail=problem)), []
        )

        assert "message key: ORDER_[bold]REJECTED[/bold]" in result.output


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
    store = ActiveCredentialStore(cache_dir)
    store.save(ActiveCredential(base_url=_BASE_URL, client_id=_CLIENT_ID))


class _PersistState:
    cache_dir: str = ""


_persist_state = _PersistState()
_persist_app = typer.Typer()


@_persist_app.callback()
def setup_persist_app(ctx: typer.Context) -> None:
    ctx.obj = CliContext(
        base_url=_BASE_URL,
        environment="sand",
        client_id=_CLIENT_ID,
        cache_dir=_persist_state.cache_dir,
        output_format=OutputFormat.TABLE,
    )


@_persist_app.command(name="cmd-that-fails")
@cli_error_handler
def cmd_fail_after_client(ctx: typer.Context) -> None:
    cli_ctx: CliContext = ctx.obj
    client_factory_mod.make_client(cli_ctx)
    raise sdk_exc.NotFoundError("not found")


@_persist_app.command(name="cmd-that-succeeds")
@cli_error_handler
def cmd_succeed_after_client(ctx: typer.Context) -> None:
    cli_ctx: CliContext = ctx.obj
    client_factory_mod.make_client(cli_ctx)


@contextmanager
def _fake_tty(is_tty: bool) -> Generator[None, None, None]:
    """Stub the shared tty probe to return *is_tty*."""
    mwhen(prompts_mod).stdin_is_tty().thenReturn(is_tty)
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
        client, cli_ctx, credential = _make_reauth_session()
        mwhen(client_factory_mod).get_active_session().thenReturn(
            (client, cli_ctx, credential),
        )
        mwhen(client_factory_mod).persist_tokens(...).thenReturn(None)
        _patch_pkce()
        mwhen(error_handler_mod).wait_for_authorization_code(
            redirect_uri=_reauth_redirect,
            state=_reauth_state,
            auth_url=...,
            interactive=...,
        ).thenReturn(_reauth_code)
        mwhen(client).exchange_authorization_code(
            code=_reauth_code,
            redirect_uri=_reauth_redirect,
            code_verifier=_reauth_verifier,
        ).thenReturn(_make_token_response())
        mwhen(client).set_credentials(...).thenReturn(None)

        app = self._make_retry_app(
            SessionInvalidError("expired", cause=SessionInvalidCause.UNKNOWN),
        )
        with _fake_tty(True):
            result = runner.invoke(app, [])

        assert result.exit_code == 0
        mv(error_handler_mod, times=1).wait_for_authorization_code(
            redirect_uri=_reauth_redirect,
            state=_reauth_state,
            auth_url=...,
            interactive=...,
        )

    def test_relogin_without_an_explicit_redirect_uri_uses_the_environment_default(
        self,
        runner: Any,
    ) -> None:
        # Given an expired session whose context states no redirect URI
        client, cli_ctx, credential = _make_reauth_session()
        cli_ctx = dataclasses.replace(cli_ctx, environment="prod", redirect_uri="")
        expected = resolve_environment(Environment.PROD).default_redirect_uri
        mwhen(client_factory_mod).get_active_session().thenReturn(
            (client, cli_ctx, credential),
        )
        mwhen(client_factory_mod).persist_tokens(...).thenReturn(None)
        _patch_pkce()
        mwhen(error_handler_mod).wait_for_authorization_code(
            redirect_uri=expected,
            state=_reauth_state,
            auth_url=...,
            interactive=...,
        ).thenReturn(_reauth_code)
        mwhen(client).exchange_authorization_code(
            code=_reauth_code,
            redirect_uri=expected,
            code_verifier=_reauth_verifier,
        ).thenReturn(_make_token_response())
        mwhen(client).set_credentials(...).thenReturn(None)

        # When the auto-relogin runs
        app = self._make_retry_app(
            SessionInvalidError("expired", cause=SessionInvalidCause.UNKNOWN),
        )
        with _fake_tty(True):
            result = runner.invoke(app, [])

        # Then production's own loopback is what the browser flow is given
        assert result.exit_code == 0
        mv(error_handler_mod, times=1).wait_for_authorization_code(
            redirect_uri=expected,
            state=_reauth_state,
            auth_url=...,
            interactive=...,
        )

    def test_relogin_against_an_overridden_authority_keeps_the_login_loopback(
        self,
        runner: Any,
    ) -> None:
        # Given a session pointed at a custom authority alongside an environment
        client, cli_ctx, credential = _make_reauth_session()
        cli_ctx = dataclasses.replace(
            cli_ctx,
            environment="prod",
            auth_base_override=_OVERRIDE_AUTH_BASE,
            redirect_uri="",
        )
        expected = resolve_custom_environment(_OVERRIDE_AUTH_BASE).default_redirect_uri
        mwhen(client_factory_mod).get_active_session().thenReturn(
            (client, cli_ctx, credential),
        )
        mwhen(client_factory_mod).persist_tokens(...).thenReturn(None)
        _patch_pkce()
        mwhen(error_handler_mod).wait_for_authorization_code(
            redirect_uri=expected,
            state=_reauth_state,
            auth_url=...,
            interactive=...,
        ).thenReturn(_reauth_code)
        mwhen(client).exchange_authorization_code(
            code=_reauth_code,
            redirect_uri=expected,
            code_verifier=_reauth_verifier,
        ).thenReturn(_make_token_response())
        mwhen(client).set_credentials(...).thenReturn(None)

        # When the auto-relogin runs
        app = self._make_retry_app(
            SessionInvalidError("expired", cause=SessionInvalidCause.UNKNOWN),
        )
        with _fake_tty(True):
            result = runner.invoke(app, [])

        # Then it advertises the loopback the original login registered
        assert result.exit_code == 0
        mv(error_handler_mod, times=1).wait_for_authorization_code(
            redirect_uri=expected,
            state=_reauth_state,
            auth_url=...,
            interactive=...,
        )

    def test_refresh_expiry_non_tty_exits(self, runner: Any) -> None:
        mwhen(client_factory_mod).get_active_session().thenReturn(None)
        mwhen(client_factory_mod).persist_tokens(...).thenReturn(None)

        app = self._make_retry_app(
            SessionInvalidError("expired", cause=SessionInvalidCause.UNKNOWN),
        )
        with _fake_tty(False):
            result = runner.invoke(app, [])

        assert result.exit_code == 2

    def test_refresh_expiry_non_tty_renders_actionable_message(
        self, runner: Any
    ) -> None:
        mwhen(client_factory_mod).get_active_session().thenReturn(None)
        mwhen(client_factory_mod).persist_tokens(...).thenReturn(None)

        app = self._make_retry_app(
            SessionInvalidError(
                "invalid_grant: Session not active",
                cause=SessionInvalidCause.SERVER_SESSION_REVOKED,
            ),
        )
        with _fake_tty(False):
            result = runner.invoke(app, [])

        assert "Session Expired" in result.output
        assert "sbplus auth login" in result.output

    def test_2fa_expiry_retries_and_succeeds(self, runner: Any) -> None:
        mwhen(client_factory_mod).get_active_session().thenReturn(None)
        mwhen(client_factory_mod).persist_tokens(...).thenReturn(None)

        app = self._make_retry_app(TwoFactorTokenExpiredError("2fa expired"))
        with _fake_tty(True):
            result = runner.invoke(app, [], input="y\n")

        assert result.exit_code == 0

    def test_2fa_expiry_second_failure_exits(self, runner: Any) -> None:
        mwhen(client_factory_mod).get_active_session().thenReturn(None)
        mwhen(client_factory_mod).persist_tokens(...).thenReturn(None)

        app = self._make_retry_app(
            TwoFactorTokenExpiredError("2fa expired"),
            TwoFactorTokenExpiredError("still expired"),
        )
        with _fake_tty(True):
            result = runner.invoke(app, [], input="y\n")

        assert result.exit_code == 6

    def test_server_revoked_session_renders_session_expired_no_usage_block(
        self,
        runner: Any,
        tmp_path: Path,
    ) -> None:
        """Regression for #435.

        Server-revoked SSO surface: when the command body raises
        ``SessionInvalidError`` and the retry path runs in a TTY, the
        rendered error MUST be the ``Session Expired`` panel with no
        preceding ``Usage: sbplus … [OPTIONS]`` block (the symptom of the
        resolver falling through to ``BadParameter`` because
        ``_reauth_oauth`` failed to thread the credential).

        The body of ``_reauth_oauth`` runs for real — only the external
        ``wait_for_authorization_code`` boundary is stubbed.
        """
        from smartbroker_plus_sdk._auth._credential_prefs import (
            CredentialPreferences,
            CredentialPreferencesStore,
        )

        prefs_store = CredentialPreferencesStore(tmp_path)
        prefs_store.save(
            f"{_reauth_auth_base}|{_reauth_client_id}",
            CredentialPreferences(
                schema_version=1, environment="sand", auth_base_override=None
            ),
        )
        client = mock(SmartbrokerClient)
        cli_ctx = CliContext(
            base_url=_reauth_auth_base,
            client_id=_reauth_client_id,
            redirect_uri=_reauth_redirect,
            cache_dir=str(tmp_path),
            output_format=OutputFormat.TABLE,
        )
        credential = Credential(
            base_url=_reauth_auth_base,
            client_id=_reauth_client_id,
        )
        mwhen(client_factory_mod).get_active_session().thenReturn(
            (client, cli_ctx, credential),
        )
        mwhen(client_factory_mod).persist_tokens(...).thenReturn(None)
        _patch_pkce()
        mwhen(error_handler_mod).wait_for_authorization_code(
            redirect_uri=_reauth_redirect,
            state=_reauth_state,
            auth_url=...,
            interactive=...,
        ).thenReturn(_reauth_code)
        mwhen(client).exchange_authorization_code(
            code=_reauth_code,
            redirect_uri=_reauth_redirect,
            code_verifier=_reauth_verifier,
        ).thenReturn(_make_token_response())
        mwhen(client).set_credentials(...).thenReturn(None)

        app = self._make_retry_app(
            SessionInvalidError(
                "invalid_grant: Session not active",
                cause=SessionInvalidCause.SERVER_SESSION_REVOKED,
            ),
            SessionInvalidError(
                "invalid_grant: Session not active",
                cause=SessionInvalidCause.SERVER_SESSION_REVOKED,
            ),
        )
        with _fake_tty(True):
            result = runner.invoke(app, [])

        assert "Usage:" not in result.output
        assert "No environment configured" not in result.output
        assert "Session Expired" in result.output
        assert result.exit_code == 2


@contextmanager
def _captured_err_console() -> Generator[Console, None, None]:
    """Swap ``error_handler_mod._err`` for a recording console and restore."""
    console = Console(stderr=True, record=True, force_terminal=False)
    real_err = error_handler_mod._err
    error_handler_mod._err = console
    try:
        yield console
    finally:
        error_handler_mod._err = real_err


def _fake_ctx_with(cli_ctx: CliContext) -> typer.Context:
    fake = mock(typer.Context)
    setattr(fake, "obj", cli_ctx)
    return cast(typer.Context, fake)


def _invoke_wrapped(wrapped: Callable[..., Any], ctx: typer.Context) -> int:
    """Call a cli_error_handler-decorated function, returning typer.Exit code."""
    try:
        wrapped(ctx=ctx)
    except typer.Exit as exit_exc:
        return exit_exc.exit_code
    return 0


def _run_handler_with_verbose(exc: BaseException, verbose: int) -> tuple[int, str]:
    """Invoke cli_error_handler against a body that raises *exc*.

    Returns the resulting exit code and the recorded stderr text.
    """

    @cli_error_handler
    def cmd(ctx: typer.Context) -> None:  # noqa: WPS441
        raise exc

    ctx = _fake_ctx_with(CliContext(verbose=verbose))
    with _captured_err_console() as console, _fake_tty(False):
        code = _invoke_wrapped(cmd, ctx)
    return code, console.export_text()


class TestOAuthServerReasonRendering:
    """The authorization server's own words reach the user, verbatim."""

    def test_a_refused_code_reports_the_refusal_not_an_expired_session(self) -> None:
        # Given the authorization server refused the code
        exc = sdk_exc.AuthorizationCodeRejectedError(
            "invalid_grant: Incorrect redirect_uri"
        )

        # When the CLI renders it
        code, output = _run_handler_with_verbose(exc, verbose=0)

        # Then the refusal is named with the server's pair, and the
        # session-expiry line is nowhere in sight
        unwrapped = " ".join(output.split())
        assert "(invalid_grant: Incorrect redirect_uri)" in unwrapped
        assert "refused the authorization code" in unwrapped
        assert "session has expired" not in unwrapped
        assert code == 2

    def test_an_expired_session_keeps_its_guidance_and_gains_the_servers_pair(
        self,
    ) -> None:
        # Given a refresh token the server refused
        exc = SessionInvalidError(
            "invalid_grant: Token is not active",
            cause=SessionInvalidCause.REFRESH_JWT_EXPIRED,
        )

        # When the CLI renders it
        _, output = _run_handler_with_verbose(exc, verbose=0)

        # Then the log-in-again guidance stands, with the server's reason
        assert "sbplus auth login" in output
        assert "(invalid_grant: Token is not active)" in output

    def test_bracketed_server_words_reach_the_user_as_written(self) -> None:
        # Given a description the server wrote square brackets into
        exc = sdk_exc.AuthorizationCodeRejectedError(
            "invalid_grant: Incorrect redirect_uri [expected /callback]"
        )

        # When the CLI renders it
        _, output = _run_handler_with_verbose(exc, verbose=0)

        # Then the bracketed text is shown, not swallowed as styling
        assert "[expected /callback]" in " ".join(output.split())

    def test_unbalanced_server_words_still_render(self) -> None:
        # Given a description whose brackets do not close
        exc = sdk_exc.AuthorizationCodeRejectedError(
            "invalid_grant: redirect_uri [/callback"
        )

        # When the CLI renders it
        _, output = _run_handler_with_verbose(exc, verbose=0)

        # Then the error block still arrives instead of failing to print
        assert "refused the authorization code" in " ".join(output.split())

    def test_a_reasonless_rejection_renders_the_guidance_alone(self) -> None:
        # Given a rejection the server gave no words for
        exc = SessionInvalidError("", cause=SessionInvalidCause.UNKNOWN)

        # When the CLI renders it
        _, output = _run_handler_with_verbose(exc, verbose=0)

        # Then no empty parentheses trail the guidance
        assert "()" not in output
        assert "sbplus auth login" in output


class TestSessionInvalidCauseRendering:
    """AC3/AC4 — panel label is invariant; verbose mode appends cause hint."""

    def test_panel_label_invariant_under_unknown_cause(self) -> None:
        exc = SessionInvalidError("expired", cause=SessionInvalidCause.UNKNOWN)
        code, output = _run_handler_with_verbose(exc, verbose=0)

        assert "Session Expired" in output
        assert "cause:" not in output
        assert code == 2

    def test_panel_label_invariant_under_server_revoked_cause(self) -> None:
        exc = SessionInvalidError(
            "Session not active", cause=SessionInvalidCause.SERVER_SESSION_REVOKED
        )
        _, output = _run_handler_with_verbose(exc, verbose=0)

        assert "Session Expired" in output
        assert "cause:" not in output

    def test_verbose_appends_cause_hint_server_session_revoked(self) -> None:
        exc = SessionInvalidError(
            "Session not active", cause=SessionInvalidCause.SERVER_SESSION_REVOKED
        )
        code, output = _run_handler_with_verbose(exc, verbose=1)

        assert "Session Expired" in output
        assert "cause: server_session_revoked" in output
        assert code == 2

    def test_verbose_appends_cause_hint_unknown(self) -> None:
        exc = SessionInvalidError("nope", cause=SessionInvalidCause.UNKNOWN)
        _, output = _run_handler_with_verbose(exc, verbose=1)

        assert "cause: unknown" in output

    def test_verbose_appends_cause_hint_refresh_jwt_expired(self) -> None:
        # Given a session rejected because the refresh JWT aged out
        exc = SessionInvalidError(
            "invalid_grant: Token is not active",
            cause=SessionInvalidCause.REFRESH_JWT_EXPIRED,
        )

        # When the error is rendered verbosely
        _, output = _run_handler_with_verbose(exc, verbose=1)

        # Then the classified cause is shown
        assert "cause: refresh_jwt_expired" in output

    def test_end_to_end_session_not_active_exits_2_with_cause(self) -> None:
        """Drive the real OAuth raise-site path for the refresh grant.

        ``_raise_for_oauth_error`` runs for real against a fake
        ``{"error":"invalid_grant","error_description":"Session not active"}``
        body. Verifies that
        ``SessionInvalidError(cause=SERVER_SESSION_REVOKED)`` propagates
        through ``cli_error_handler``, the panel says ``Session Expired``,
        and the resulting exit code is ``2``.
        """
        from smartbroker_plus_sdk._auth import _oauth as oauth_mod

        captured: dict[str, BaseException] = {}

        def _record(raised: BaseException) -> None:
            captured["exc"] = raised

        @cli_error_handler
        def cmd(ctx: typer.Context) -> None:  # noqa: WPS441
            response = httpx.Response(
                400,
                json={
                    "error": "invalid_grant",
                    "error_description": "Session not active",
                },
            )
            try:
                oauth_mod._raise_for_oauth_error(response, "refresh_token")
            except BaseException as raised:
                _record(raised)
                raise

        ctx = _fake_ctx_with(CliContext(verbose=0))
        with _captured_err_console() as console, _fake_tty(False):
            code = _invoke_wrapped(cmd, ctx)

        propagated = captured["exc"]
        assert isinstance(propagated, SessionInvalidError)
        assert propagated.cause == SessionInvalidCause.SERVER_SESSION_REVOKED
        assert "Session Expired" in console.export_text()
        assert code == 2


_EXHAUSTED_HEADLINE = "Retry Exhausted: All 3 retries exhausted"


def _exhausted(final: sdk_exc.SmartbrokerApiError) -> sdk_exc.RetryExhaustedError:
    return sdk_exc.RetryExhaustedError("All 3 retries exhausted", last_error=final)


def _lines(output: str) -> list[str]:
    return [line.rstrip() for line in output.splitlines()]


class TestRetryExhaustedNamesItsFinalError:
    """An exhausted retry says how the last attempt ended."""

    @pytest.mark.parametrize(
        ("final", "expected_line"),
        [
            pytest.param(
                sdk_exc.ServerError("HTTP 503", status_code=503),
                "  last error: Server Error: HTTP 503",
                id="server-fault",
            ),
            pytest.param(
                sdk_exc.NetworkError("GET /quotes failed: timed out"),
                "  last error: Network Error: GET /quotes failed: timed out",
                id="transport-failure",
            ),
        ],
    )
    def test_final_error_line_sits_directly_beneath_the_headline(
        self, final: sdk_exc.SmartbrokerApiError, expected_line: str
    ) -> None:
        code, output = _run_handler_with_verbose(_exhausted(final), verbose=0)

        lines = _lines(output)
        assert lines[lines.index(_EXHAUSTED_HEADLINE) + 1] == expected_line
        assert code == 7

    def test_final_error_message_is_shown_as_written(self) -> None:
        final = sdk_exc.ServerError("upstream said [bold]down[/bold]")

        _, output = _run_handler_with_verbose(_exhausted(final), verbose=0)

        assert "  last error: Server Error: upstream said [bold]down[/bold]" in _lines(
            output
        )

    def test_other_errors_gain_no_final_error_line(self) -> None:
        exc = sdk_exc.ServerError("HTTP 503", status_code=503)

        code, output = _run_handler_with_verbose(exc, verbose=0)

        assert "last error:" not in output
        assert code == 5


_STATUS_LINE_CASES = [
    pytest.param(
        sdk_exc.ServerError("HTTP 503", status_code=503),
        "  status: 503",
        id="no-problem-body",
    ),
    pytest.param(
        sdk_exc.ServerError(
            problem_detail=ProblemDetail(status=500, title="Internal Server Error"),
            status_code=502,
        ),
        "  status: 502",
        id="wire-status-over-the-documents",
    ),
    pytest.param(
        ValidationError(problem_detail=ProblemDetail(status=400, title="Bad Request")),
        "  status: 400",
        id="document-status-as-fallback",
    ),
    pytest.param(
        _exhausted(sdk_exc.ServerError("HTTP 503", status_code=503)),
        "  status: 503",
        id="exhausted-retry-shows-the-final-errors",
    ),
]


class TestVerboseStatusLine:
    """``-v`` shows the status for every error that has one."""

    @pytest.mark.parametrize(("exc", "expected_line"), _STATUS_LINE_CASES)
    def test_status_line_shows_the_wire_status(
        self, exc: sdk_exc.SmartbrokerApiError, expected_line: str
    ) -> None:
        _, output = _run_handler_with_verbose(exc, verbose=1)

        assert expected_line in _lines(output)

    def test_documents_status_is_not_shown_beside_the_wire_status(self) -> None:
        exc = sdk_exc.ServerError(
            problem_detail=ProblemDetail(status=500, title="Internal Server Error"),
            status_code=502,
        )

        _, output = _run_handler_with_verbose(exc, verbose=1)

        status_lines = [line for line in _lines(output) if line.startswith("  status:")]
        assert status_lines == ["  status: 502"]

    def test_status_line_needs_verbose(self) -> None:
        exc = sdk_exc.ServerError("HTTP 503", status_code=503)

        _, output = _run_handler_with_verbose(exc, verbose=0)

        assert "status:" not in output

    @pytest.mark.parametrize(
        "exc",
        [
            sdk_exc.NetworkError("GET /quotes failed: timed out"),
            _exhausted(sdk_exc.NetworkError("GET /quotes failed: timed out")),
        ],
        ids=["transport-failure", "exhausted-on-a-transport-failure"],
    )
    def test_no_status_line_when_no_status_exists(
        self, exc: sdk_exc.SmartbrokerApiError
    ) -> None:
        _, output = _run_handler_with_verbose(exc, verbose=1)

        assert "status:" not in output


# --- _reauth_oauth + 2FA retry contract ---

_reauth_auth_base = "http://api.example.com"
_reauth_redirect = "http://127.0.0.1:8765/cb"
_reauth_client_id = "reauth-client"
_reauth_verifier = "verifier_fixed_value"
_reauth_state = "state_fixed_value"
_reauth_challenge = "challenge_fixed_value"
_reauth_code = "auth_code_returned"
_OVERRIDE_AUTH_BASE = "https://sso.example.test/realms/custom"
_sentinel_endpoints = AuthEndpoints(
    token_url="https://sentinel.example/token",
    auth_url="https://sentinel.example/auth",
    logout_url="https://sentinel.example/logout",
    api_base_url="https://sentinel.example",
    default_redirect_uri="http://127.0.0.1:8765/callback",
)


def _make_reauth_session() -> tuple[Any, CliContext, Credential]:
    client = mock(SmartbrokerClient)
    cli_ctx = CliContext(
        base_url=_reauth_auth_base,
        environment="sand",
        client_id=_reauth_client_id,
        redirect_uri=_reauth_redirect,
        cache_dir="",
        output_format=OutputFormat.TABLE,
    )
    account = Credential(
        base_url=_reauth_auth_base,
        client_id=_reauth_client_id,
    )
    return client, cli_ctx, account


def _patch_pkce() -> None:
    mwhen(error_handler_mod).generate_code_verifier().thenReturn(
        _reauth_verifier,
    ).thenReturn(_reauth_state)
    mwhen(error_handler_mod).generate_code_challenge(_reauth_verifier).thenReturn(
        _reauth_challenge,
    )


def _make_token_response() -> TokenResponse:
    return TokenResponse(
        access_token="ACC",
        refresh_token="REF",
        expires_in=900,
        token_type="Bearer",
    )


class TestReauthOauth:
    """Direct unit coverage for ``_reauth_oauth`` (the load-bearing slice-c path)."""

    def test_returns_silently_when_no_active_session(self) -> None:
        mwhen(client_factory_mod).get_active_session().thenReturn(None)
        error_handler_mod._reauth_oauth()  # must not raise

    def test_drives_browser_exchange_set_credentials_and_persist(self) -> None:
        client, cli_ctx, account = _make_reauth_session()
        mwhen(client_factory_mod).get_active_session().thenReturn(
            (client, cli_ctx, account),
        )
        _patch_pkce()
        expected_url = build_authorize_url(
            auth_base=resolve_environment(Environment.SAND).auth_url,
            client_id=_reauth_client_id,
            redirect_uri=_reauth_redirect,
            code_challenge=_reauth_challenge,
            state=_reauth_state,
        )
        mwhen(error_handler_mod).wait_for_authorization_code(
            redirect_uri=_reauth_redirect,
            state=_reauth_state,
            auth_url=expected_url,
            interactive=...,
        ).thenReturn(_reauth_code)
        mwhen(client).exchange_authorization_code(
            code=_reauth_code,
            redirect_uri=_reauth_redirect,
            code_verifier=_reauth_verifier,
        ).thenReturn(_make_token_response())
        mwhen(client).set_credentials(
            access_token="ACC",
            refresh_token="REF",
            expires_in=900,
        ).thenReturn(None)
        mwhen(client_factory_mod).persist_tokens(client, cli_ctx, account).thenReturn(
            None
        )

        error_handler_mod._reauth_oauth()

        mv(client, times=1).exchange_authorization_code(
            code=_reauth_code,
            redirect_uri=_reauth_redirect,
            code_verifier=_reauth_verifier,
        )
        mv(client, times=1).set_credentials(
            access_token="ACC",
            refresh_token="REF",
            expires_in=900,
        )
        mv(client_factory_mod, times=1).persist_tokens(client, cli_ctx, account)

    def test_auth_url_derived_from_resolve_sentinel(self) -> None:
        client, cli_ctx, account = _make_reauth_session()
        mwhen(client_factory_mod).get_active_session().thenReturn(
            (client, cli_ctx, account),
        )
        mwhen(client_factory_mod)._resolve_endpoints_or_raise(...).thenReturn(
            _sentinel_endpoints,
        )
        _patch_pkce()
        sentinel_expected_url = build_authorize_url(
            auth_base=_sentinel_endpoints.auth_url,
            client_id=_reauth_client_id,
            redirect_uri=_reauth_redirect,
            code_challenge=_reauth_challenge,
            state=_reauth_state,
        )
        mwhen(error_handler_mod).wait_for_authorization_code(
            redirect_uri=_reauth_redirect,
            state=_reauth_state,
            auth_url=sentinel_expected_url,
            interactive=...,
        ).thenReturn(_reauth_code)
        mwhen(client).exchange_authorization_code(
            code=_reauth_code,
            redirect_uri=_reauth_redirect,
            code_verifier=_reauth_verifier,
        ).thenReturn(_make_token_response())
        mwhen(client).set_credentials(...).thenReturn(None)
        mwhen(client_factory_mod).persist_tokens(client, cli_ctx, account).thenReturn(
            None,
        )

        error_handler_mod._reauth_oauth()

        mv(error_handler_mod, times=1).wait_for_authorization_code(
            redirect_uri=_reauth_redirect,
            state=_reauth_state,
            auth_url=sentinel_expected_url,
            interactive=...,
        )

    def test_a_non_interactive_session_is_never_offered_manual_entry(self) -> None:
        client, cli_ctx, account = _make_reauth_session()
        cli_ctx = dataclasses.replace(cli_ctx, non_interactive=True)
        mwhen(client_factory_mod).get_active_session().thenReturn(
            (client, cli_ctx, account),
        )
        _patch_pkce()
        mwhen(error_handler_mod).wait_for_authorization_code(
            redirect_uri=_reauth_redirect,
            state=_reauth_state,
            auth_url=...,
            interactive=False,
        ).thenReturn(_reauth_code)
        mwhen(client).exchange_authorization_code(...).thenReturn(
            _make_token_response(),
        )
        mwhen(client).set_credentials(...).thenReturn(None)
        mwhen(client_factory_mod).persist_tokens(client, cli_ctx, account).thenReturn(
            None,
        )

        with _fake_tty(True):
            error_handler_mod._reauth_oauth()

        mv(error_handler_mod, times=1).wait_for_authorization_code(
            redirect_uri=_reauth_redirect,
            state=_reauth_state,
            auth_url=...,
            interactive=False,
        )


def _make_2fa_retry_app(guard: TwoFactorGuardedHttpTransport) -> typer.Typer:
    app = typer.Typer()

    def cmd(_: typer.Context) -> None:  # noqa: WPS441
        guard.request_void("DELETE", "/v1/x")

    app.command()(cli_error_handler(cmd))
    return app


class TestRetryReacquires2faToken:
    """End-to-end contract test for the 2FA branch of ``_run_with_retry``.

    Slice (c)'s 2FA branch deliberately re-runs ``func`` without an explicit
    2FA refresh call, on the assumption that the wrapped function will
    naturally re-acquire a 2FA token through a guarded transport. This test
    pins that contract using a real ``TwoFactorGuardedHttpTransport``: a
    fresh ``acquire_approved_token`` must fire on the retry call.
    """

    def test_guard_acquires_new_2fa_token_on_each_retry_call(
        self,
        runner: Any,
    ) -> None:
        http = cast(HttpTransport, mock(HttpTransport))
        two_fa = mock(TwoFactorClient)
        mwhen(two_fa).acquire_approved_token("bearer-tok", ...).thenReturn(
            "tok-1",
        ).thenReturn("tok-2")
        mwhen(http).request_void(...).thenRaise(
            TwoFactorTokenExpiredError("expired"),
        ).thenReturn(None)
        mwhen(client_factory_mod).get_active_session().thenReturn(None)
        mwhen(client_factory_mod).persist_tokens(...).thenReturn(None)

        guard = TwoFactorGuardedHttpTransport(
            http=http,
            two_factor=two_fa,
            bearer_source=lambda: "bearer-tok",
        )

        with _fake_tty(True):
            result = runner.invoke(_make_2fa_retry_app(guard), [], input="y\n")

        assert result.exit_code == 0
        mv(two_fa, times=2).acquire_approved_token("bearer-tok", ...)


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


class TestCliConfigurationErrorRendering:
    """``CliConfigurationError`` renders via the labelled Rich panel."""

    def test_exit_code_is_two(self, runner: Any) -> None:
        result = runner.invoke(
            _make_app_raising(
                CliConfigurationError(
                    "No environment configured. Run 'sbplus auth login' first.",
                )
            ),
            [],
        )
        assert result.exit_code == 2

    def test_rendered_with_configuration_error_label(self, runner: Any) -> None:
        result = runner.invoke(
            _make_app_raising(
                CliConfigurationError(
                    "No environment configured. Run 'sbplus auth login' first.",
                )
            ),
            [],
        )
        assert "Configuration Error" in result.output
        assert "No environment configured" in result.output

    def test_no_usage_block(self, runner: Any) -> None:
        result = runner.invoke(
            _make_app_raising(
                CliConfigurationError(
                    "No environment configured. Run 'sbplus auth login' first.",
                )
            ),
            [],
        )
        assert "Usage:" not in result.output

    def test_bare_not_configured_error_unchanged(self, runner: Any) -> None:
        """Plain ``NotConfiguredError`` still renders the bare message."""
        result = runner.invoke(
            _make_app_raising(NotConfiguredError("some bare message")),
            [],
        )
        assert "Configuration Error" not in result.output
        assert "some bare message" in result.output
