"""The CLI test harness itself: isolation, capture, TTY simulation, fail-closed."""

from __future__ import annotations

import importlib
import io
import json
import logging
import os
import sys
import tempfile
import webbrowser
from pathlib import Path
from typing import Any, BinaryIO, Callable, ContextManager, TextIO

import httpx
import pytest
import typer.testing as typer_testing
from mockito import when
from rich import box
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

import smartbroker_plus_sdk.__main__ as module_entry
from tests._colour_forcing import COLOUR_FORCING_ENV
from tests._fake_broker import (
    B2B,
    REQUEST_CAP,
    FakeBroker,
    UnroutedRequestError,
)
from tests._fake_browser import (
    FakeBrowser,
)
from tests._seeding import (
    Seeder,
)
from tests._token_state import (
    EXPIRED,
    session_ending_in,
)
from tests._wire_shapes import (
    portfolio_json,
)
from tests.cli._box_glyphs import (
    cells,
    header_cells,
)
from tests.cli._browser_slot import (
    BrowserSlot,
    UnexpectedBrowserError,
)
from tests.cli._fresh_sbplus import (
    run_on_a_terminal,
)
from tests.cli._harness import (
    CliResult,
    Sbplus,
)
from tests.cli._help_tree import (
    panel_rows,
)

_PORTFOLIOS = f"{B2B}/portfolios"
_HEALTH = f"{B2B}/health"
_TRANSPORT_LOGGER = "smartbroker_plus_sdk._transport._http_transport"
_RUNNER_STREAM = typer_testing._NamedTextIOWrapper
_LOUD_STDERR_THEN_STDOUT = (
    "import sys; sys.stderr.write('e' * 200_000); sys.stdout.write('x' * 1_000_000)"
)


def _is_open(descriptor: int) -> bool:
    try:
        os.fstat(descriptor)
    except OSError:
        return False
    return True


def _broken_answer(request: httpx.Request) -> httpx.Response:
    raise AssertionError("the route's own check failed")


def _rendered(renderable: object, *, legacy_windows: bool, ascii_only: bool) -> str:
    """``renderable`` as Rich draws it on a console of the given kind.

    ``ascii_only`` writes to a cp1252 stream, a codec without box glyphs.
    """
    raw = io.BytesIO()
    stream = io.TextIOWrapper(raw, encoding="cp1252" if ascii_only else "utf-8")
    console = Console(file=stream, width=40, legacy_windows=legacy_windows)
    console.print(renderable)
    stream.flush()
    return raw.getvalue().decode(stream.encoding)


def _orders_table() -> Table:
    table = Table(title="Orders")
    table.add_column("Number")
    table.add_column("Status")
    table.add_row("ORD1", "OPEN")
    return table


def _windows_text_stream(
    buffer: BinaryIO, name: str, mode: str, **kwargs: Any
) -> TextIO:
    """The runner's stream, ending each written line as Windows text mode does."""
    if "w" in mode:
        kwargs["newline"] = "\r\n"
    return _RUNNER_STREAM(buffer, name, mode, **kwargs)


class TestLineEndings:
    """A run reads back with LF line ends whatever the platform writes.

    On Windows the runner's text streams write CRLF, as a console would
    show; tests compare lines, so the harness reads them back the way
    Click's own result does.
    """

    def test_crlf_written_by_a_run_reads_back_as_lf(self, sbplus: Sbplus) -> None:
        when(typer_testing)._NamedTextIOWrapper(...).thenAnswer(_windows_text_stream)

        printed = sbplus("--version")
        refused = sbplus("no-such-command")

        assert printed.stdout.endswith("\n")
        assert refused.exit_code != 0
        assert refused.stderr.endswith("\n")
        for result in (printed, refused):
            assert "\r" not in result.output + result.stdout + result.stderr


class TestUnforcedColour:
    """In-process runs never see the CI runner's colour forcing.

    Typer decides once, as it is imported, whether to force a terminal; the
    harness imports it from inside a run, so that run's environment decides.
    """

    def test_typer_forces_no_terminal(self) -> None:
        rich_utils = importlib.import_module("typer.rich_utils")

        assert rich_utils.FORCE_TERMINAL is not True

    def test_a_run_sees_no_variable_that_forces_a_terminal(
        self, sbplus: Sbplus, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        for name in COLOUR_FORCING_ENV:
            monkeypatch.setenv(name, "1")
        seen: dict[str, str | None] = {}
        enter = module_entry.main

        def record_then_enter() -> None:
            seen.update({name: os.environ.get(name) for name in COLOUR_FORCING_ENV})
            enter()

        when(module_entry).main().thenAnswer(record_then_enter)

        sbplus("--version")

        assert seen == dict.fromkeys(COLOUR_FORCING_ENV)


class TestFailClosed:
    def test_an_unrouted_request_fails_the_run_and_is_recorded(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.credential()

        result = sbplus("health", "check")

        assert result.exit_code != 0
        assert "no FakeBroker route" in result.output
        assert [req.url.path for req in broker.unrouted] == [_HEALTH]
        broker.unrouted.clear()

    def test_an_sdk_client_on_the_broker_fails_closed_too(
        self, broker: FakeBroker
    ) -> None:
        client = httpx.Client(transport=httpx.MockTransport(broker))

        with pytest.raises(UnroutedRequestError):
            client.get("https://api.example.test/anything")

        broker.unrouted.clear()

    def test_a_route_answers_and_records(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.credential()
        route = broker.on("GET", _HEALTH)

        result = sbplus("health", "check")

        assert result.exit_code == 0, result.output
        assert route.hits == 1
        assert route.requests[0].headers["Authorization"] == "Bearer access-sand"

    def test_a_raising_answer_exits_one_and_is_recorded(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.credential()
        broker.on("GET", _HEALTH, answer=_broken_answer)

        result = sbplus("health", "check")

        assert result.exit_code == 1
        assert [str(error) for error in broker.errors] == [
            "the route's own check failed"
        ]
        broker.errors.clear()

    def test_verify_fails_on_a_raising_answer(self, broker: FakeBroker) -> None:
        broker.on("GET", "/x", answer=_broken_answer)
        client = httpx.Client(transport=httpx.MockTransport(broker))
        with pytest.raises(AssertionError):
            client.get("https://h.test/x")

        with pytest.raises(AssertionError, match="route answers raised"):
            broker.verify()

        broker.errors.clear()
        broker.verify()

    def test_verify_fails_on_an_unrouted_request(self, broker: FakeBroker) -> None:
        client = httpx.Client(transport=httpx.MockTransport(broker))
        with pytest.raises(UnroutedRequestError):
            client.get("https://h.test/nowhere")

        with pytest.raises(AssertionError, match="no FakeBroker route answered"):
            broker.verify()

        broker.unrouted.clear()

    def test_a_deliberate_fault_is_not_an_answer_error(
        self, broker: FakeBroker
    ) -> None:
        broker.on("GET", "/x", raises=httpx.ConnectError("down"))
        client = httpx.Client(transport=httpx.MockTransport(broker))

        with pytest.raises(httpx.ConnectError):
            client.get("https://h.test/x")

        assert broker.errors == []

    def test_a_limited_route_steps_aside_for_the_next(self, broker: FakeBroker) -> None:
        broker.on("GET", "/x/{id}", status=503, times=1)
        broker.on("GET", "/x/{id}", json={"ok": True})
        client = httpx.Client(transport=httpx.MockTransport(broker))

        statuses = [client.get("https://h.test/x/1").status_code for _ in range(2)]

        assert statuses == [503, 200]

    def test_paged_serves_the_row_cursor(self, broker: FakeBroker) -> None:
        broker.paged("GET", "/rows", list(range(5)))
        client = httpx.Client(transport=httpx.MockTransport(broker))

        page = client.get(
            "https://h.test/rows", params={"pageOffset": "3", "pageSize": "2"}
        ).json()

        assert page == {"items": [2, 3], "size": 2, "total": 5}

    @pytest.mark.parametrize(
        "params",
        [
            pytest.param({"pageSize": "2"}, id="no-offset"),
            pytest.param({"pageOffset": "1"}, id="no-size"),
        ],
    )
    def test_paged_refuses_a_page_request_without_its_cursor(
        self, broker: FakeBroker, params: dict[str, str]
    ) -> None:
        broker.paged("GET", "/rows", list(range(5)))
        client = httpx.Client(transport=httpx.MockTransport(broker))

        with pytest.raises(AssertionError, match="page request without"):
            client.get("https://h.test/rows", params=params)

        assert len(broker.errors) == 1
        broker.errors.clear()

    def test_paged_fails_a_walk_that_does_not_terminate(
        self, broker: FakeBroker
    ) -> None:
        broker.paged("GET", "/rows", [])
        client = httpx.Client(transport=httpx.MockTransport(broker))
        first_page = {"pageOffset": "1", "pageSize": "2"}
        for _ in range(REQUEST_CAP):
            client.get("https://h.test/rows", params=first_page)

        with pytest.raises(AssertionError, match="did not terminate"):
            client.get("https://h.test/rows", params=first_page)

        assert len(broker.errors) == 1
        broker.errors.clear()

    def test_paged_records_the_offsets_it_served(self, broker: FakeBroker) -> None:
        route = broker.paged("GET", "/rows", list(range(5)))
        client = httpx.Client(transport=httpx.MockTransport(broker))

        for offset in ("1", "3"):
            client.get(
                "https://h.test/rows", params={"pageOffset": offset, "pageSize": "2"}
            )

        assert route.offsets == [1, 3]


class TestTokenEndpoint:
    def test_an_expired_bearer_is_refreshed_with_a_rotated_pair(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = seed.credential(token=EXPIRED)
        route = broker.on("GET", _HEALTH)

        result = sbplus("health", "check")

        assert result.exit_code == 0, result.output
        assert broker.oauth.forms()[0]["grant_type"] == "refresh_token"
        assert broker.oauth.forms()[0]["refresh_token"] == "refresh-sand"
        latest = broker.oauth.latest
        assert route.requests[0].headers["Authorization"] == (
            f"Bearer {latest.access_token}"
        )
        stored = seed.token(credential)
        assert stored is not None
        assert stored.refresh_token == latest.refresh_token

    def test_a_rejected_refresh_ends_the_session(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.credential(token=EXPIRED)
        broker.oauth.reject_refresh()

        result = sbplus("--non-interactive", "health", "check")

        assert result.exit_code == 11
        assert broker.api_requests() == []


class TestIsolation:
    def test_each_test_gets_its_own_cache_directory(
        self, sbplus: Sbplus, cache_dir: Path, tmp_path: Path
    ) -> None:
        assert cache_dir.parent == tmp_path
        assert os.environ["SMARTBROKER_CACHE_DIR"] == str(cache_dir)

    def test_the_operator_environment_does_not_leak_in(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        seed.credential()
        monkeypatch.setenv("SMARTBROKER_PORTFOLIO", "PF001")
        broker.on("GET", _PORTFOLIOS, json=[portfolio_json()])

        result = sbplus("portfolios", "get")

        assert result.exit_code == 2
        assert "--portfolio" in result.stderr

    def test_env_reaches_the_run(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.credential()
        broker.on("GET", _PORTFOLIOS, json=[portfolio_json()])

        result = sbplus("portfolios", "get", env={"SMARTBROKER_PORTFOLIO": "PF001"})

        assert result.exit_code == 0, result.output


class TestCapture:
    def test_exit_code_and_streams_are_captured_apart(self, sbplus: Sbplus) -> None:
        result = sbplus("--env", "garbage", "auth", "status")

        assert result.exit_code == 2
        assert result.stdout == ""
        assert "'garbage' is not a valid environment" in result.stderr
        assert result.stderr in result.output

    def test_a_successful_command_exits_zero(self, sbplus: Sbplus) -> None:
        result = sbplus("auth", "status")

        assert result.exit_code == 0
        assert "sbplus auth login" in result.stdout

    def test_flat_undoes_line_wrapping_per_stream(self) -> None:
        result = CliResult(1, "out\n  more\nerr  wrapped\n", "err  wrapped\n", "")

        assert result.flat == "out more err wrapped"
        assert result.flat_stderr == "err wrapped"


class TestTtySimulation:
    def test_a_piped_stdout_defaults_to_json(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.credential()
        broker.on("GET", _PORTFOLIOS, json=[portfolio_json()])

        result = sbplus("portfolios", "list")

        assert json.loads(result.stdout)[0]["id"] == "PF001"

    def test_a_terminal_stdout_defaults_to_a_table(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.credential()
        broker.on("GET", _PORTFOLIOS, json=[portfolio_json()])

        result = sbplus("portfolios", "list", stdout_tty=True)

        assert "Portfolios" in result.stdout
        assert "PF001" in result.stdout

    def test_a_terminal_stdin_enables_prompts(
        self, sbplus: Sbplus, tmp_path: Path
    ) -> None:
        order_file = tmp_path / "calc.json"
        order_file.write_text(
            json.dumps({"orderData": {"isin": "DE0007100000", "units": 1}}),
            encoding="utf-8",
        )
        argv = ("orders", "place", "--portfolio", "P1", "--order-data-file")

        piped = sbplus(*argv, str(order_file), input="y\n")
        interactive = sbplus(*argv, str(order_file), input="n\n", tty=True)

        assert "Proceed?" not in piped.output
        assert "Proceed?" in interactive.output
        assert "aborted by user" in piped.stdout
        assert "aborted by user" in interactive.stdout


@pytest.mark.skipif(sys.platform == "win32", reason="pseudo-terminals are POSIX-only")
class TestPseudoTerminal:
    def test_a_child_filling_stderr_still_shows_everything(self) -> None:
        """More stderr than a pipe holds must not stall the terminal's reader."""
        command = [sys.executable, "-c", _LOUD_STDERR_THEN_STDOUT]

        result = run_on_a_terminal(command, dict(os.environ))

        assert result.returncode == 0
        assert result.stdout == "x" * 1_000_000
        assert result.stderr == "e" * 200_000

    def test_a_failed_stderr_file_leaves_no_terminal_end_open(self) -> None:
        import pty

        opened: list[int] = []

        def recording_openpty() -> tuple[int, int]:
            ends = os.openpty()
            opened.extend(ends)
            return ends

        when(pty).openpty().thenAnswer(recording_openpty)
        when(tempfile).TemporaryFile().thenRaise(OSError("no space left on device"))

        with pytest.raises(OSError, match="no space left"):
            run_on_a_terminal([sys.executable, "-c", "pass"], dict(os.environ))

        assert [end for end in opened if _is_open(end)] == []


class TestFakeBrowser:
    def test_an_error_callback_fails_the_login(
        self, sbplus: Sbplus, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        browser.error("access_denied")

        result = sbplus(
            "--redirect-uri",
            browser.redirect_uri,
            "--client-id",
            "test-client",
            "--client-secret",
            "s",
            "auth",
            "login",
            "--env",
            "sand",
            input="y\n\n",
        )

        assert result.exit_code == 2
        assert "access_denied" in result.output
        assert browser.authorize_params()["redirect_uri"] == browser.redirect_uri
        assert broker.oauth.token_requests == []

    def test_a_browser_nobody_asked_for_fails_the_test(
        self, browser_slot: BrowserSlot
    ) -> None:
        with pytest.raises(UnexpectedBrowserError):
            webbrowser.open("https://auth.example.test/authorize")

        browser_slot.refused.clear()


class TestSessionEnd:
    def test_a_session_ending_soon_is_announced_and_its_warning_consumed(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        session_end_warning: Callable[[], ContextManager[None]],
    ) -> None:
        seed.credential(token=session_ending_in(3))
        broker.on("GET", _HEALTH)

        with session_end_warning():
            result = sbplus("health", "check")

        assert result.exit_code == 0, result.output
        assert "Your session ends on" in result.stderr
        assert "Your session ends on" not in result.stdout


class TestRecordedSleeps:
    def test_retries_back_off_without_sleeping(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        recorded_sleeps: list[float],
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        seed.credential()
        probe = broker.on("GET", _HEALTH, raises=httpx.ConnectError("down"))

        with caplog.at_level(logging.WARNING, logger=_TRANSPORT_LOGGER):
            result = sbplus("health", "check")

        assert result.exit_code == 7
        assert probe.hits == 4
        assert recorded_sleeps == [1.0, 2.0, 4.0]


class TestBoxGlyphs:
    @pytest.mark.parametrize(
        ("legacy_windows", "ascii_only"),
        [(False, False), (True, False), (False, True)],
        ids=["rounded-and-heavy", "legacy-windows-square", "ascii"],
    )
    def test_boxes_read_the_same_in_every_glyph_set(
        self, legacy_windows: bool, ascii_only: bool
    ) -> None:
        console = {"legacy_windows": legacy_windows, "ascii_only": ascii_only}
        panel = Panel("first row", title="Options", title_align="left", box=box.ROUNDED)
        help_output = _rendered(panel, **console)
        output = _rendered(_orders_table(), **console)
        body = next(line for line in output.splitlines() if "ORD1" in line)

        assert panel_rows(help_output, "Options") == ["first row"]
        assert header_cells(output) == ["Number", "Status"]
        assert [cell for cell in cells(body) if cell] == ["ORD1", "OPEN"]
