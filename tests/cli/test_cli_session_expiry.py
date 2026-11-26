"""The CLI's session surface: persisted expiry, status line, notice, exit 11."""

import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Generator, Optional

import httpx
import pytest
import typer
from mockito import mock, verify, when

import smartbroker_plus_sdk._cli._auth_cmd as auth_cmd_mod
import smartbroker_plus_sdk._cli._client_factory as client_factory_mod
import smartbroker_plus_sdk._cli._error_handler as error_handler_mod
import smartbroker_plus_sdk._cli._prompts as prompts_mod
import smartbroker_plus_sdk._cli._refresh_bearer as refresh_bearer_mod
from smartbroker_plus_sdk import (
    ActiveCredential,
    ActiveCredentialStore,
    CachedToken,
    FileTokenCache,
    SessionInvalidCause,
    SessionInvalidError,
    SmartbrokerClient,
    TokenResponse,
)
from smartbroker_plus_sdk._auth._oauth import SESSION_RECOVERY
from smartbroker_plus_sdk._cli._app import app as sbplus_app
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._credential import (
    Credential,
    CredentialEntry,
    entry_for,
)
from smartbroker_plus_sdk._cli._error_handler import cli_error_handler
from smartbroker_plus_sdk._cli._output_format import OutputFormat

_BASE_URL = "http://api.example.com"
_CLIENT_ID = "session-client"
_KEY = f"{_BASE_URL}|{_CLIENT_ID}"
_DAY = 24 * 60 * 60
_STDOUT_LINE = "command output"
_NOTICE_FRAGMENT = "Your session ends on"
# Clock drift between seeding the cache and reading it back.
_TOLERANCE = 5


@pytest.fixture(autouse=True)
def library_warnings(
    caplog: pytest.LogCaptureFixture,
) -> Generator[None, None, None]:
    """Consume the library's own near-expiry record; its tests live elsewhere."""
    with caplog.at_level(logging.WARNING, logger="smartbroker_plus_sdk"):
        yield


def _flat(text: str) -> str:
    """Undo the console's line wrapping."""
    return " ".join(text.split())


def _seed(cache_dir: Path, refresh_expires_at: Optional[float]) -> None:
    FileTokenCache(cache_dir).save(
        _KEY,
        CachedToken(
            access_token="access",
            refresh_token="refresh",
            expires_at=time.time() + 3600,
            refresh_expires_at=refresh_expires_at,
        ),
    )
    ActiveCredentialStore(cache_dir).save(
        ActiveCredential(base_url=_BASE_URL, client_id=_CLIENT_ID),
    )


def _stored_expiry(cache_dir: Path) -> Optional[float]:
    stored = FileTokenCache(cache_dir).load(_KEY)
    assert stored is not None
    return stored.refresh_expires_at


def _ctx(cache_dir: Path, *, non_interactive: bool = False) -> CliContext:
    return CliContext(
        base_url=_BASE_URL,
        environment="sand",
        client_id=_CLIENT_ID,
        cache_dir=str(cache_dir),
        output_format=OutputFormat.TABLE,
        non_interactive=non_interactive,
    )


def _token_response(refresh_expires_in: Optional[int]) -> TokenResponse:
    return TokenResponse(
        access_token="new-access",
        refresh_token="new-refresh",
        expires_in=300,
        token_type="Bearer",
        refresh_expires_in=refresh_expires_in,
    )


class _AppState:
    ctx: CliContext = CliContext()
    exc: Exception = RuntimeError("unset")


_state = _AppState()
_app = typer.Typer()


@_app.callback()
def setup_app(ctx: typer.Context) -> None:
    ctx.obj = _state.ctx


@_app.command(name="build")
@cli_error_handler
def build_client(ctx: typer.Context) -> None:
    client_factory_mod.make_client(ctx.obj)
    typer.echo(_STDOUT_LINE)


@_app.command(name="fail")
@cli_error_handler
def fail(ctx: typer.Context) -> None:
    raise _state.exc


@_app.command(name="build-then-fail")
@cli_error_handler
def build_then_fail(ctx: typer.Context) -> None:
    client_factory_mod.make_client(ctx.obj)
    raise _state.exc


def _client_app(ctx: CliContext) -> typer.Typer:
    """The app whose ``build`` command builds a client and prints one line."""
    _state.ctx = ctx
    return _app


def _raising_app(ctx: CliContext, exc: Exception) -> typer.Typer:
    """The app whose ``fail`` command raises *exc*."""
    _state.ctx = ctx
    _state.exc = exc
    return _app


class TestPersistAndReseed:
    """The session expiry survives the trip through the token cache."""

    def test_make_client_reseeds_the_cached_expiry(self, tmp_path: Path) -> None:
        end = time.time() + 20 * _DAY
        _seed(tmp_path, end)

        client = client_factory_mod.make_client(_ctx(tmp_path))

        assert client.refresh_expires_at == pytest.approx(end, abs=_TOLERANCE)

    def test_make_client_leaves_an_unrecorded_expiry_unknown(
        self, tmp_path: Path
    ) -> None:
        _seed(tmp_path, None)

        client = client_factory_mod.make_client(_ctx(tmp_path))

        assert client.refresh_expires_at is None

    def test_persist_tokens_writes_the_clients_expiry(self, tmp_path: Path) -> None:
        _seed(tmp_path, None)
        ctx = _ctx(tmp_path)
        client = client_factory_mod.make_client(ctx)
        client.set_credentials(
            access_token="a",
            refresh_token="r",
            expires_in=300,
            refresh_expires_at=time.time() + 10 * _DAY,
        )

        client_factory_mod.persist_tokens(
            client, ctx, Credential(base_url=_BASE_URL, client_id=_CLIENT_ID)
        )

        assert _stored_expiry(tmp_path) == pytest.approx(
            time.time() + 10 * _DAY, abs=_TOLERANCE
        )

    def test_the_stored_end_does_not_move_without_a_token_response(
        self, runner: Any, tmp_path: Path
    ) -> None:
        end = time.time() + 20 * _DAY
        _seed(tmp_path, end)

        for _ in range(3):
            runner.invoke(_client_app(_ctx(tmp_path)), ["build"])

        assert _stored_expiry(tmp_path) == end

    def test_a_past_end_survives_a_command_that_exits_eleven(
        self, runner: Any, tmp_path: Path
    ) -> None:
        end = time.time() - 10
        _seed(tmp_path, end)
        when(prompts_mod).stdin_is_tty().thenReturn(False)
        ended = SessionInvalidError(
            "invalid_grant: Token is not active",
            cause=SessionInvalidCause.REFRESH_JWT_EXPIRED,
        )

        result = runner.invoke(_raising_app(_ctx(tmp_path), ended), ["build-then-fail"])

        assert result.exit_code == 11
        assert _stored_expiry(tmp_path) == end
        status = runner.invoke(
            sbplus_app, ["--cache-dir", str(tmp_path), "auth", "status"]
        )
        assert "(UTC), ended" in status.output

    def test_an_implicit_refresh_persists_the_new_expiry(self, tmp_path: Path) -> None:
        _seed(tmp_path, time.time() + _DAY)
        client = client_factory_mod.make_client(_ctx(tmp_path))
        when(client._httpx).post(...).thenReturn(
            httpx.Response(
                200,
                json={
                    "access_token": "rotated-access",
                    "refresh_token": "rotated-refresh",
                    "expires_in": 300,
                    "token_type": "Bearer",
                    "refresh_expires_in": 25 * _DAY,
                },
            )
        )

        client.refresh_access_token()

        assert _stored_expiry(tmp_path) == pytest.approx(
            time.time() + 25 * _DAY, abs=_TOLERANCE
        )

    def test_login_persists_the_expiry(self, runner: Any, tmp_path: Path) -> None:
        fake_client = mock(SmartbrokerClient)
        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(fake_client)
        when(auth_cmd_mod).make_cached_client(...).thenReturn(fake_client)
        when(auth_cmd_mod).wait_for_authorization_code(...).thenReturn("code")
        when(fake_client).exchange_authorization_code(...).thenReturn(
            _token_response(30 * _DAY)
        )

        result = runner.invoke(
            sbplus_app,
            [
                "--cache-dir",
                str(tmp_path),
                "--base-url",
                _BASE_URL,
                "--client-id",
                _CLIENT_ID,
                "--client-secret",
                "secret",  # pragma: allowlist secret
                "auth",
                "login",
                "--env",
                "sand",
            ],
            input="y\n\n",
        )

        assert result.exit_code == 0
        assert _stored_expiry(tmp_path) == pytest.approx(
            time.time() + 30 * _DAY, abs=_TOLERANCE
        )

    def test_login_refresh_of_a_cached_token_persists_the_expiry(
        self, tmp_path: Path
    ) -> None:
        _seed(tmp_path, None)
        fake_client = mock(SmartbrokerClient)
        when(auth_cmd_mod).make_client_no_auth(...).thenReturn(fake_client)
        when(auth_cmd_mod).make_cached_client(...).thenReturn(fake_client)
        when(fake_client).set_credentials(...).thenReturn(None)
        when(fake_client).refresh_access_token().thenReturn(_token_response(9 * _DAY))
        cached = FileTokenCache(tmp_path).load(_KEY)
        assert cached is not None
        entry = CredentialEntry(
            cache_key=_KEY,
            base_url=_BASE_URL,
            client_id=_CLIENT_ID,
            alias=None,
            environment="sand",
            auth_base_override=None,
            is_active=True,
        )

        refreshed = auth_cmd_mod._try_refresh(
            _ctx(tmp_path), entry, cached, FileTokenCache(tmp_path)
        )

        assert refreshed
        assert _stored_expiry(tmp_path) == pytest.approx(
            time.time() + 9 * _DAY, abs=_TOLERANCE
        )

    def test_auth_refresh_persists_the_expiry(self, tmp_path: Path) -> None:
        _seed(tmp_path, None)
        fake_client = mock(SmartbrokerClient)
        when(refresh_bearer_mod).make_cached_client(...).thenReturn(fake_client)
        when(fake_client).set_credentials(...).thenReturn(None)
        when(fake_client).refresh_access_token().thenReturn(_token_response(5 * _DAY))
        cache = FileTokenCache(tmp_path)
        cached = cache.load(_KEY)
        assert cached is not None

        refresh_bearer_mod.refresh_bearer(
            _ctx(tmp_path),
            entry_for(_KEY, None, active_key=_KEY),
            cached,
            cache,
        )

        assert _stored_expiry(tmp_path) == pytest.approx(
            time.time() + 5 * _DAY, abs=_TOLERANCE
        )

    def test_automatic_relogin_records_the_new_expiry(self) -> None:
        exchanged = {
            "access_token": "new-access",
            "refresh_token": "new-refresh",
            "expires_in": 300,
            "token_type": "Bearer",
            "refresh_expires_in": 30 * _DAY,
        }
        token_endpoint = httpx.Client(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(200, json=exchanged)
            )
        )
        client = SmartbrokerClient(
            _BASE_URL,
            "https://auth.example.test/token",
            client_id=_CLIENT_ID,
            httpx_client=token_endpoint,
        )
        ctx = CliContext(
            base_url=_BASE_URL,
            environment="sand",
            client_id=_CLIENT_ID,
            redirect_uri="http://127.0.0.1:8765/cb",
        )
        credential = Credential(base_url=_BASE_URL, client_id=_CLIENT_ID)
        when(client_factory_mod).get_active_session().thenReturn(
            (client, ctx, credential)
        )
        when(client_factory_mod).persist_tokens(...).thenReturn(None)
        when(error_handler_mod).wait_for_authorization_code(...).thenReturn("code")

        with token_endpoint:
            error_handler_mod._reauth_oauth()

        assert client.refresh_expires_at == pytest.approx(
            time.time() + 30 * _DAY, abs=_TOLERANCE
        )
        assert client._oauth.access_token == "new-access"
        verify(client_factory_mod).persist_tokens(client, ctx, credential)


class TestAuthStatusShowsTheSessionEnd:
    def _status(self, runner: Any, tmp_path: Path, *extra: str) -> str:
        result = runner.invoke(
            sbplus_app, ["--cache-dir", str(tmp_path), "auth", "status", *extra]
        )
        assert result.exit_code == 0
        return str(result.output)

    def test_shows_the_end_date_and_the_days_left(
        self, runner: Any, tmp_path: Path
    ) -> None:
        end = time.time() + 12 * _DAY + 3600
        _seed(tmp_path, end)
        end_date = datetime.fromtimestamp(end, tz=timezone.utc).date().isoformat()

        output = self._status(runner, tmp_path)

        assert f"Session ends: {end_date} (UTC), 12 days left" in output

    def test_shows_unknown_when_the_end_was_never_recorded(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _seed(tmp_path, None)

        output = self._status(runner, tmp_path)

        assert "Session ends: unknown" in output

    def test_a_past_end_reads_as_ended(self, runner: Any, tmp_path: Path) -> None:
        _seed(tmp_path, time.time() - _DAY)

        output = self._status(runner, tmp_path)

        assert "(UTC), ended" in output

    def test_the_table_view_has_a_session_column(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _seed(tmp_path, time.time() + 3 * _DAY + 3600)

        output = self._status(runner, tmp_path, "--all")

        # The table wraps its cells, so only the pieces are stable.
        assert "Session" in output
        assert "days left" in output


class TestNearExpiryNotice:
    @pytest.mark.parametrize("non_interactive", [False, True])
    def test_one_stderr_line_within_seven_days(
        self, runner: Any, tmp_path: Path, non_interactive: bool
    ) -> None:
        end = time.time() + 3 * _DAY + 3600
        _seed(tmp_path, end)
        end_date = datetime.fromtimestamp(end, tz=timezone.utc).date().isoformat()
        app = _client_app(_ctx(tmp_path, non_interactive=non_interactive))

        result = runner.invoke(app, ["build"])

        assert result.exit_code == 0
        assert result.stdout == f"{_STDOUT_LINE}\n"
        assert result.stderr.count(_NOTICE_FRAGMENT) == 1
        assert f"{_NOTICE_FRAGMENT} {end_date} (UTC), 3 days left." in result.stderr
        assert "sbplus auth logout" in _flat(result.stderr)
        assert "sbplus auth login" in _flat(result.stderr)

    def test_no_notice_beyond_seven_days(self, runner: Any, tmp_path: Path) -> None:
        _seed(tmp_path, time.time() + 8 * _DAY)

        result = runner.invoke(_client_app(_ctx(tmp_path)), ["build"])

        assert result.exit_code == 0
        assert result.stderr == ""

    def test_no_notice_when_the_end_is_unknown(
        self, runner: Any, tmp_path: Path
    ) -> None:
        _seed(tmp_path, None)

        result = runner.invoke(_client_app(_ctx(tmp_path)), ["build"])

        assert result.stderr == ""

    def test_the_notice_never_names_a_token(self, runner: Any, tmp_path: Path) -> None:
        _seed(tmp_path, time.time() + _DAY)

        result = runner.invoke(_client_app(_ctx(tmp_path)), ["build"])

        assert "access" not in result.stderr
        assert "refresh" not in result.stderr
        assert _CLIENT_ID not in result.stderr


def _rejected_refresh() -> SessionInvalidError:
    """Raise an ended session through the library's own token-endpoint mapping."""
    rejecting = httpx.Client(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(
                400,
                json={
                    "error": "invalid_grant",
                    "error_description": "Session not active",
                },
            )
        )
    )
    client = SmartbrokerClient(
        _BASE_URL, "https://auth.example.test/token", httpx_client=rejecting
    )
    client.set_credentials("access", "refresh", expires_in=0)
    with rejecting, pytest.raises(SessionInvalidError) as caught:
        client.refresh_access_token()
    return caught.value


class TestSessionInvalidExitsEleven:
    def _expired(self) -> SessionInvalidError:
        return _rejected_refresh()

    def test_renders_the_server_words_it_carries_not_the_message_text(
        self, runner: Any, tmp_path: Path
    ) -> None:
        when(prompts_mod).stdin_is_tty().thenReturn(False)
        exc = SessionInvalidError(
            "a message laid out some other way",
            cause=SessionInvalidCause.UNKNOWN,
            server_message="invalid_grant: Token is not active",
        )

        result = runner.invoke(_raising_app(_ctx(tmp_path), exc), ["fail"])

        stderr = _flat(result.stderr)
        assert "(invalid_grant: Token is not active)" in stderr
        assert "laid out some other way" not in stderr

    @pytest.mark.parametrize(
        "is_tty,non_interactive", [(False, False), (False, True), (True, True)]
    )
    def test_exits_eleven_without_opening_a_browser(
        self,
        runner: Any,
        tmp_path: Path,
        is_tty: bool,
        non_interactive: bool,
    ) -> None:
        when(prompts_mod).stdin_is_tty().thenReturn(is_tty)
        when(error_handler_mod).wait_for_authorization_code(...).thenReturn("code")
        app = _raising_app(
            _ctx(tmp_path, non_interactive=non_interactive), self._expired()
        )

        result = runner.invoke(app, ["fail"])

        assert result.exit_code == 11
        assert "Session Expired" in result.stderr
        verify(error_handler_mod, times=0).wait_for_authorization_code(...)

    def test_the_message_names_both_commands(self, runner: Any, tmp_path: Path) -> None:
        when(prompts_mod).stdin_is_tty().thenReturn(False)

        result = runner.invoke(_raising_app(_ctx(tmp_path), self._expired()), ["fail"])

        assert "sbplus auth logout" in _flat(result.stderr)
        assert "sbplus auth login" in _flat(result.stderr)

    def test_the_recovery_path_is_named_once(self, runner: Any, tmp_path: Path) -> None:
        when(prompts_mod).stdin_is_tty().thenReturn(False)

        result = runner.invoke(_raising_app(_ctx(tmp_path), self._expired()), ["fail"])

        stderr = _flat(result.stderr)
        assert "invalid_grant: Session not active" in stderr
        assert SESSION_RECOVERY not in stderr
