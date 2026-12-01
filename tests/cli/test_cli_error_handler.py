"""How a failing command reports itself: exit code, error block, re-login.

Every failure here is provoked on the wire — an HTTP status, a problem
document, a broken body, a refused token grant — and read back the way an
operator sees it: the exit code and what ``sbplus`` printed to stderr. The
exit codes are the table documented in ``skills/sbplus/reference.md``.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
import pytest

from tests._fake_broker import (
    B2B,
    FakeBroker,
)
from tests._fake_browser import (
    FakeBrowser,
    require_free_port,
)
from tests._seeding import (
    SeededCredential,
    Seeder,
)
from tests._token_state import (
    EXPIRED,
)
from tests.cli._harness import (
    CliResult,
    Sbplus,
)

_TRANSPORT_LOGGER = "smartbroker_plus_sdk._transport._http_transport"
_CANCEL_PATH = f"{B2B}/portfolios/P1/orders/ord-1"
_PORTFOLIOS_PATH = f"{B2B}/portfolios"
_CANCEL = ("orders", "cancel", "ord-1", "--portfolio", "P1")
_LIST = ("portfolios", "list")
_RETIRED_EXIT_CODE = 6
_SUCCESS_EXIT_CODE = 0
_REFERENCE = Path(__file__).parents[2] / "skills" / "sbplus" / "reference.md"
_EXIT_CODES_HEADING = "## Exit codes"
_EXHAUSTED_HEADLINE = "Retry Exhausted: All 3 retries exhausted"
_SAND_AUTH_HOST = "auth.sand.paas.winning.wocio.de"
_CUSTOM_AUTH_BASE = "https://sso.example.test/realms/custom"
_CUSTOM_API = "https://api.example.test"
_PROD_AUTH_BASE = "https://secure.smartbrokerplus.de/realms/smartbroker"
_PROD_LOOPBACK = "http://127.0.0.1:9442/reachme"
_CUSTOM_LOOPBACK = "http://127.0.0.1:8765/callback"
_CACHED_SECRET = "cached-secret"  # pragma: allowlist secret
_ROTATED_SECRET = "rotated-secret"  # pragma: allowlist secret
_THREAD_GRACE = 2.0
_SESSION_ENDED = (
    "Your session has ended. Run 'sbplus auth logout', then 'sbplus auth login'"
    " to start a new one."
)


def _lines(text: str) -> list[str]:
    return [line.rstrip() for line in text.splitlines()]


def _problem(status: int, **properties: object) -> dict[str, object]:
    body: dict[str, object] = {"status": status, "title": "Request rejected"}
    if properties:
        body["properties"] = properties
    return body


def _interrupt(request: httpx.Request) -> httpx.Response:
    raise KeyboardInterrupt


def _documented_exit_codes() -> dict[int, str]:
    """The ``Code`` -> ``Meaning`` columns of the reference's exit-code table."""
    text = _REFERENCE.read_text(encoding="utf-8")
    section = text.split(_EXIT_CODES_HEADING, 1)[1].split("\n## ", 1)[0]
    documented: dict[int, str] = {}
    for line in section.splitlines():
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if cells and cells[0].isdigit():
            documented[int(cells[0])] = cells[1]
    return documented


def _require_registered_loopback(redirect_uri: str) -> None:
    """Fail under CI, skip elsewhere, unless the registered port can be bound."""
    port = urlparse(redirect_uri).port
    assert port is not None
    require_free_port(port)


def _headline(stderr: str) -> str:
    """The first line the error block printed."""
    return next(line for line in _lines(stderr) if line)


def _s256(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


@dataclass(frozen=True)
class _Failure:
    """One way a command can fail on the wire, and how the CLI reports it.

    Attributes:
        argv: The command that meets the failure.
        status: The status the API answers with.
        json: A JSON body, or ``None``.
        content: A raw body, used when ``json`` is ``None``.
        raises: An exception the network raises instead of answering.
        interrupt: The operator presses Ctrl-C while the request is in flight.
        session_ended: The bearer is expired and the refresh is refused.
        unconfigured: No credential is cached at all; nothing is routed.
        exit_code: The documented exit code.
        meaning: The code's ``Meaning`` in the reference's exit-code table.
        headline: What the first line of stderr starts with.
    """

    argv: tuple[str, ...]
    exit_code: int
    meaning: str
    headline: str
    status: int = 200
    json: object = None
    content: bytes = b""
    raises: BaseException | None = None
    interrupt: bool = False
    session_ended: bool = False
    unconfigured: bool = False

    def arrange(self, seed: Seeder, broker: FakeBroker) -> None:
        """Seed the credential and route the failure."""
        if self.unconfigured:
            return
        if self.session_ended:
            seed.credential(token=EXPIRED)
            broker.oauth.reject_refresh()
            return
        seed.credential()
        method, path = (
            ("DELETE", _CANCEL_PATH)
            if self.argv == _CANCEL
            else ("GET", _PORTFOLIOS_PATH)
        )
        if self.interrupt:
            broker.on(method, path, answer=_interrupt)
        elif self.raises:
            broker.on(method, path, raises=self.raises)
        elif self.json is None:
            broker.on(method, path, status=self.status, content=self.content)
        else:
            broker.on(method, path, status=self.status, json=self.json)


_AUTH_MEANING = "Usage, configuration, authentication or authorization"
_EXIT_CODE_TABLE = [
    pytest.param(
        _Failure(
            _CANCEL,
            4,
            "Validation",
            "Validation Error:",
            status=400,
            json=_problem(400),
        ),
        id="400-validation",
    ),
    pytest.param(
        _Failure(
            _CANCEL,
            4,
            "Validation",
            "Validation Error:",
            status=412,
            json=_problem(412),
        ),
        id="412-validation",
    ),
    pytest.param(
        _Failure(_CANCEL, 2, _AUTH_MEANING, "Authentication Error:", status=401),
        id="401-auth",
    ),
    pytest.param(
        _Failure(_CANCEL, 2, _AUTH_MEANING, "Authorization Error:", status=403),
        id="403-forbidden",
    ),
    pytest.param(
        _Failure(
            _LIST,
            2,
            _AUTH_MEANING,
            "No credential configured. Run 'sbplus auth login'",
            unconfigured=True,
        ),
        id="not-configured",
    ),
    pytest.param(
        _Failure(_CANCEL, 3, "Not found", "Not Found:", status=404),
        id="404-not-found",
    ),
    pytest.param(
        _Failure(_CANCEL, 5, "Server error", "Server Error:", status=503),
        id="5xx-not-retried",
    ),
    pytest.param(
        _Failure(_LIST, 7, "Retries exhausted", "Retry Exhausted:", status=503),
        id="5xx-on-get",
    ),
    pytest.param(
        _Failure(
            _CANCEL,
            8,
            "Network",
            "Network Error:",
            raises=httpx.ConnectError("down"),
        ),
        id="network",
    ),
    pytest.param(
        _Failure(
            _LIST,
            9,
            "Response parse",
            "Response Parse Error:",
            content=b"not json",
        ),
        id="unparseable-body",
    ),
    pytest.param(
        _Failure(
            _CANCEL,
            10,
            "Price query failed",
            "Price Query Failed:",
            status=400,
            json=_problem(400, messageKey="REQUEST_ERROR"),
        ),
        id="price-query-failed",
    ),
    pytest.param(
        _Failure(_LIST, 11, "Session expired", "Session Expired:", session_ended=True),
        id="session-ended",
    ),
    pytest.param(
        _Failure(_CANCEL, 1, "Unclassified failure", "Error: HTTP 418", status=418),
        id="unmapped-status",
    ),
    pytest.param(
        _Failure(_CANCEL, 130, "Interrupted", "Interrupted", interrupt=True),
        id="interrupted",
    ),
]
_FAILURES = [
    failure
    for param in _EXIT_CODE_TABLE
    for failure in param.values
    if isinstance(failure, _Failure)
]


class TestExitCodeTable:
    """Each documented exit code, reached through a real command."""

    @pytest.mark.parametrize("failure", _EXIT_CODE_TABLE)
    def test_the_failure_exits_with_its_documented_code(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        caplog: pytest.LogCaptureFixture,
        failure: _Failure,
    ) -> None:
        failure.arrange(seed, broker)

        with caplog.at_level(logging.WARNING, logger=_TRANSPORT_LOGGER):
            result = sbplus(*failure.argv)

        assert result.exit_code == failure.exit_code, result.output
        assert _headline(result.stderr).startswith(failure.headline), result.stderr

    @pytest.mark.parametrize("failure", _EXIT_CODE_TABLE)
    def test_the_code_means_what_the_reference_says(self, failure: _Failure) -> None:
        documented = _documented_exit_codes()

        assert documented.get(failure.exit_code) == failure.meaning

    def test_every_documented_failure_code_is_reached_here(self) -> None:
        documented = set(_documented_exit_codes())

        reached = {failure.exit_code for failure in _FAILURES}

        assert documented - reached == {_SUCCESS_EXIT_CODE, _RETIRED_EXIT_CODE}

    def test_the_retired_code_stays_retired(self) -> None:
        documented = _documented_exit_codes()

        assert documented[_RETIRED_EXIT_CODE].startswith("Retired")
        assert _RETIRED_EXIT_CODE not in {failure.exit_code for failure in _FAILURES}


def _refuse_cancel(seed: Seeder, broker: FakeBroker, status: int, body: object) -> None:
    seed.credential()
    broker.on("DELETE", _CANCEL_PATH, status=status, json=body)


def _relogin(sbplus: Sbplus, *argv: str) -> CliResult:
    """Run a command on an interactive terminal, where re-login may open a browser.

    The login's manual-entry helper runs on a thread of its own; it is let
    finish before the test ends, so it never wakes after ``sleep`` is unstubbed.
    """
    before = set(threading.enumerate())
    try:
        return sbplus(*argv, tty=True)
    finally:
        for thread in set(threading.enumerate()) - before:
            thread.join(_THREAD_GRACE)


def _end_session(
    seed: Seeder, broker: FakeBroker, description: str = "Token is not active"
) -> SeededCredential:
    credential = seed.credential(token=EXPIRED)
    broker.oauth.reject_refresh(description)
    return credential


class TestServerTextIsShownAsWritten:
    """Text the server supplies reaches the user literally, never as markup."""

    def test_the_headline_keeps_the_titles_markup(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        title = "Upstream said [bold]down[/bold]"
        _refuse_cancel(seed, broker, 503, _problem(503) | {"title": title})

        result = sbplus(*_CANCEL)

        assert result.exit_code == 5
        assert _headline(result.stderr) == f"Server Error: {title}"

    def test_violations_keep_their_markup(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        violations = [{"attribute": "[red]isin[/red]", "message": "[i]blank[/i]"}]
        _refuse_cancel(seed, broker, 400, _problem(400, violations=violations))

        result = sbplus(*_CANCEL)

        assert "    [red]isin[/red]: [i]blank[/i]" in _lines(result.stderr)

    def test_the_verbose_detail_keeps_its_markup(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        body = _problem(400) | {"detail": "units [bold]must[/bold] be whole"}
        _refuse_cancel(seed, broker, 400, body)

        result = sbplus("-v", *_CANCEL)

        assert "  detail: units [bold]must[/bold] be whole" in _lines(result.stderr)


class TestViolationsRendering:
    def test_violations_are_listed_without_verbose(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        violations = [
            {"attribute": "isin", "message": "must not be blank"},
            {"attribute": "units", "message": "must be positive"},
        ]
        _refuse_cancel(seed, broker, 400, _problem(400, violations=violations))

        result = sbplus(*_CANCEL)

        assert "violations:" in result.stderr
        assert "isin: must not be blank" in result.stderr
        assert "units: must be positive" in result.stderr

    def test_no_violations_block_when_the_document_has_none(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _refuse_cancel(seed, broker, 400, _problem(400))

        result = sbplus(*_CANCEL)

        assert "violations:" not in result.stderr


class TestMessageKeyRendering:
    def test_the_key_is_shown_without_verbose(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _refuse_cancel(seed, broker, 400, _problem(400, messageKey="ORDER_LIMIT_X"))

        result = sbplus(*_CANCEL)

        assert "message key: ORDER_LIMIT_X" in result.stderr

    def test_no_key_line_without_a_key(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _refuse_cancel(seed, broker, 400, _problem(400))

        result = sbplus(*_CANCEL)

        assert "message key" not in result.stderr

    def test_a_keyed_not_found_shows_its_key(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _refuse_cancel(seed, broker, 404, _problem(404, messageKey="ORDER_UNKNOWN"))

        result = sbplus(*_CANCEL)

        assert result.exit_code == 3
        assert "message key: ORDER_UNKNOWN" in result.stderr

    def test_key_markup_is_shown_as_written(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        key = "ORDER_[bold]REJECTED[/bold]"
        _refuse_cancel(seed, broker, 400, _problem(400, messageKey=key))

        result = sbplus(*_CANCEL)

        assert f"message key: {key}" in result.stderr


class TestRetryExhaustedNamesItsFinalError:
    """An exhausted retry says how the last attempt ended."""

    @pytest.mark.parametrize(
        ("failure", "expected_line"),
        [
            pytest.param(
                {"status": 503},
                "  last error: Server Error: HTTP 503",
                id="server-fault",
            ),
            pytest.param(
                {"raises": httpx.ConnectError("timed out")},
                f"  last error: Network Error: GET {_PORTFOLIOS_PATH} failed: timed out",
                id="transport-failure",
            ),
            pytest.param(
                {
                    "status": 503,
                    "json": _problem(503) | {"title": "said [bold]x[/bold]"},
                },
                "  last error: Server Error: said [bold]x[/bold]",
                id="final-message-as-written",
            ),
        ],
    )
    def test_the_final_error_sits_directly_beneath_the_headline(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        caplog: pytest.LogCaptureFixture,
        failure: dict[str, Any],
        expected_line: str,
    ) -> None:
        seed.credential()
        broker.on("GET", _PORTFOLIOS_PATH, **failure)

        with caplog.at_level(logging.WARNING, logger=_TRANSPORT_LOGGER):
            result = sbplus(*_LIST)

        lines = _lines(result.stderr)
        assert result.exit_code == 7
        assert lines[lines.index(_EXHAUSTED_HEADLINE) + 1] == expected_line

    def test_other_errors_gain_no_final_error_line(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.credential()
        broker.on("DELETE", _CANCEL_PATH, status=503)

        result = sbplus(*_CANCEL)

        assert result.exit_code == 5
        assert "last error:" not in result.stderr


class TestVerboseStatusLine:
    """``-v`` shows the wire status of every error that has one."""

    def _status_lines(self, result: CliResult) -> list[str]:
        return [line for line in _lines(result.stderr) if line.startswith("  status:")]

    def test_a_server_fault_without_a_problem_body(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.credential()
        broker.on("DELETE", _CANCEL_PATH, status=503)

        result = sbplus("-v", *_CANCEL)

        assert self._status_lines(result) == ["  status: 503"]

    def test_the_wire_status_wins_over_the_documents(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _refuse_cancel(seed, broker, 502, _problem(500))

        result = sbplus("-v", *_CANCEL)

        assert self._status_lines(result) == ["  status: 502"]

    def test_an_exhausted_retry_shows_its_final_attempts_status(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        seed.credential()
        broker.on("GET", _PORTFOLIOS_PATH, status=503)

        with caplog.at_level(logging.WARNING, logger=_TRANSPORT_LOGGER):
            result = sbplus("-v", *_LIST)

        assert self._status_lines(result) == ["  status: 503"]

    def test_verbose_adds_the_documents_detail(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        body = _problem(400) | {"detail": "units must be a whole number"}
        _refuse_cancel(seed, broker, 400, body)

        quiet = sbplus(*_CANCEL)
        verbose = sbplus("-v", *_CANCEL)

        assert "detail:" not in quiet.stderr
        assert "  detail: units must be a whole number" in _lines(verbose.stderr)

    def test_the_status_line_needs_verbose(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.credential()
        broker.on("DELETE", _CANCEL_PATH, status=503)

        result = sbplus(*_CANCEL)

        assert "status:" not in result.stderr

    @pytest.mark.parametrize(
        "argv", [_CANCEL, _LIST], ids=["transport-failure", "exhausted-on-one"]
    )
    def test_no_status_line_when_no_response_arrived(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        caplog: pytest.LogCaptureFixture,
        argv: tuple[str, ...],
    ) -> None:
        seed.credential()
        down = httpx.ConnectError("timed out")
        broker.on("DELETE", _CANCEL_PATH, raises=down)
        broker.on("GET", _PORTFOLIOS_PATH, raises=down)

        with caplog.at_level(logging.WARNING, logger=_TRANSPORT_LOGGER):
            result = sbplus("-v", *argv)

        assert result.exit_code in {7, 8}
        assert "status:" not in result.stderr


class TestSessionEndedRendering:
    """An ended session: one label, our guidance, the server's own words."""

    @pytest.mark.parametrize(
        "description",
        ["Token is not active", "Session not active", "nope"],
    )
    def test_the_label_is_the_same_whatever_the_cause(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, description: str
    ) -> None:
        _end_session(seed, broker, description)

        result = sbplus(*_LIST)

        assert result.exit_code == 11
        assert "Session Expired:" in result.stderr
        assert "cause:" not in result.stderr

    @pytest.mark.parametrize(
        ("description", "cause"),
        [
            ("Session not active", "server_session_revoked"),
            ("Token is not active", "refresh_jwt_expired"),
            ("nope", "unknown"),
        ],
    )
    def test_verbose_names_the_classified_cause(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        description: str,
        cause: str,
    ) -> None:
        _end_session(seed, broker, description)

        result = sbplus("-v", *_LIST)

        assert result.exit_code == 11
        assert "Session Expired:" in result.stderr
        assert f"  cause: {cause}" in _lines(result.stderr)

    def test_the_guidance_is_trailed_by_the_servers_pair(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _end_session(seed, broker)

        result = sbplus(*_LIST)

        assert (
            f"Session Expired: {_SESSION_ENDED} (invalid_grant: Token is not active)"
            in result.flat_stderr
        )

    def test_a_reasonless_refusal_leaves_no_empty_parentheses(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _end_session(seed, broker, description="")

        result = sbplus(*_LIST)

        assert "()" not in result.stderr
        assert f"{_SESSION_ENDED} (invalid_grant)" in result.flat_stderr

    @pytest.mark.parametrize(
        "options",
        [(), ("--non-interactive",)],
        ids=["no-terminal", "non-interactive"],
    )
    def test_without_an_interactive_terminal_no_browser_opens(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, options: tuple[str, ...]
    ) -> None:
        _end_session(seed, broker)

        result = sbplus(*options, *_LIST, tty=bool(options))

        assert result.exit_code == 11
        assert "re-authenticating" not in result.stderr


class TestAutomaticRelogin:
    """An ended session on an interactive terminal logs in again, then retries."""

    def test_the_browser_login_completes_and_the_command_is_retried(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        credential = _end_session(seed, broker)
        listed = broker.on("GET", _PORTFOLIOS_PATH, json=[])

        result = _relogin(sbplus, "--redirect-uri", browser.redirect_uri, *_LIST)

        assert result.exit_code == 0, result.output
        assert "Session expired — re-authenticating..." in result.stderr
        assert listed.hits == 1
        assert listed.requests[0].headers["Authorization"] == (
            f"Bearer {broker.oauth.latest.access_token}"
        )
        stored = seed.token(credential)
        assert stored is not None
        assert stored.access_token == broker.oauth.latest.access_token

    def test_the_browser_is_sent_to_the_credentials_authorization_server(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        _end_session(seed, broker)
        broker.on("GET", _PORTFOLIOS_PATH, json=[])

        _relogin(sbplus, "--redirect-uri", browser.redirect_uri, *_LIST)

        opened = urlparse(browser.opened[0])
        params = browser.authorize_params()
        assert opened.hostname == _SAND_AUTH_HOST
        assert params["client_id"] == "test-client"
        assert params["redirect_uri"] == browser.redirect_uri
        assert params["code_challenge_method"] == "S256"

    def test_the_code_is_exchanged_with_the_advertised_verifier(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        _end_session(seed, broker)
        broker.on("GET", _PORTFOLIOS_PATH, json=[])

        _relogin(sbplus, "--redirect-uri", browser.redirect_uri, *_LIST)

        exchange = broker.oauth.forms()[-1]
        assert exchange["grant_type"] == "authorization_code"
        assert exchange["code"] == browser.code
        assert exchange["redirect_uri"] == browser.redirect_uri
        assert _s256(exchange["code_verifier"]) == (
            browser.authorize_params()["code_challenge"]
        )

    def test_without_an_explicit_redirect_uri_the_environments_own_is_used(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        _require_registered_loopback(_PROD_LOOPBACK)
        seed.credential("prod", token=EXPIRED)
        broker.oauth.reject_refresh()
        broker.on("GET", _PORTFOLIOS_PATH, json=[])

        result = _relogin(sbplus, *_LIST)

        assert result.exit_code == 0, result.output
        assert browser.authorize_params()["redirect_uri"] == _PROD_LOOPBACK

    def test_a_custom_server_credential_logs_in_again_there_on_its_loopback(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        _require_registered_loopback(_CUSTOM_LOOPBACK)
        seed.custom_server(_CUSTOM_AUTH_BASE, base_url=_CUSTOM_API, token=EXPIRED)
        broker.oauth.reject_refresh()
        broker.on("GET", _PORTFOLIOS_PATH, json=[])

        result = _relogin(sbplus, *_LIST)

        assert result.exit_code == 0, result.output
        assert browser.opened[0].startswith(_CUSTOM_AUTH_BASE)
        assert browser.authorize_params()["redirect_uri"] == _CUSTOM_LOOPBACK

    def test_a_matching_selector_does_not_move_the_login_loopback(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        _require_registered_loopback(_PROD_LOOPBACK)
        seed.credential("prod", token=EXPIRED)
        broker.oauth.reject_refresh()
        broker.on("GET", _PORTFOLIOS_PATH, json=[])

        result = _relogin(
            sbplus, "--env", "prod", "--auth-base-url", _PROD_AUTH_BASE, *_LIST
        )

        assert result.exit_code == 0, result.output
        assert browser.opened[0].startswith(_PROD_AUTH_BASE)
        assert browser.authorize_params()["redirect_uri"] == _PROD_LOOPBACK

    def test_a_conflicting_selector_ends_before_a_token_request_or_browser(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        """An ended session on a terminal never reaches re-login past the refusal.

        The client factory refuses the selector first, so neither the refresh
        that would fail nor the browser login after it is ever attempted.
        """
        _end_session(seed, broker)

        result = _relogin(sbplus, "--env", "prod", *_LIST)

        assert result.exit_code == 2
        assert "re-authenticating" not in result.stderr
        assert broker.requests == []

    def test_a_session_still_ended_after_relogin_exits_eleven_without_usage(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker, browser: FakeBrowser
    ) -> None:
        # Regression for #435: the retry must resolve the credential's own
        # environment instead of falling through to a usage error.
        _end_session(seed, broker, "Session not active")
        broker.oauth.expires_in = 0
        broker.on("GET", _PORTFOLIOS_PATH, json=[])

        result = _relogin(sbplus, "--redirect-uri", browser.redirect_uri, *_LIST)

        assert result.exit_code == 11
        assert "Session Expired:" in result.stderr
        assert "Usage:" not in result.output
        assert "No authorization server is stored" not in result.output

    def test_a_command_without_a_session_of_its_own_exits_eleven(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        # 'auth refresh' builds no command session, so there is nothing to
        # log in again for: no browser opens (the fixture would refuse it).
        _end_session(seed, broker)

        result = _relogin(sbplus, "auth", "refresh")

        assert result.exit_code == 11
        assert "re-authenticating" not in result.stderr


class TestRefusedCodeRendering:
    """A code refused during re-login is reported as such, in the server's words."""

    @pytest.mark.parametrize(
        "description",
        [
            "Incorrect redirect_uri",
            "Incorrect redirect_uri [expected /callback]",
            "redirect_uri [/callback",
        ],
        ids=["plain", "bracketed", "unbalanced"],
    )
    def test_the_refusal_is_named_with_the_servers_pair(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        browser: FakeBrowser,
        description: str,
    ) -> None:
        _end_session(seed, broker)
        broker.oauth.reject_code(description)

        result = _relogin(sbplus, "--redirect-uri", browser.redirect_uri, *_LIST)

        stderr = result.flat_stderr
        assert result.exit_code == 2
        assert (
            "Authorization Code Rejected: The authorization server refused the"
            " authorization code, so the login did not complete."
            f" (invalid_grant: {description})"
        ) in stderr
        assert "session has ended" not in stderr


class TestTokensPersistedAfterTheCommand:
    """The session a command opened is written back when the command ends."""

    def test_a_differing_supplied_secret_is_never_persisted(
        self, sbplus: Sbplus, seed: Seeder
    ) -> None:
        credential = seed.credential(client_secret=_CACHED_SECRET)

        result = sbplus("--client-secret", _ROTATED_SECRET, *_LIST)

        assert result.exit_code == 2
        stored = seed.token(credential)
        assert stored is not None
        assert stored.client_secret == _CACHED_SECRET
        assert stored.access_token == credential.access_token

    @pytest.mark.parametrize(
        ("status", "exit_code"), [(200, 0), (404, 3)], ids=["success", "failure"]
    )
    def test_the_bound_secret_is_kept_whatever_the_outcome(
        self,
        sbplus: Sbplus,
        seed: Seeder,
        broker: FakeBroker,
        status: int,
        exit_code: int,
    ) -> None:
        credential = seed.credential(client_secret=_CACHED_SECRET)
        broker.on("GET", _PORTFOLIOS_PATH, status=status, json=[])

        result = sbplus("--client-secret", _CACHED_SECRET, *_LIST)

        assert result.exit_code == exit_code
        stored = seed.token(credential)
        assert stored is not None
        assert stored.client_secret == _CACHED_SECRET
        assert stored.access_token == credential.access_token


class TestNotConfiguredRendering:
    def test_a_missing_credential_is_reported_bare(self, sbplus: Sbplus) -> None:
        # The labelled panel for a configuration error lives in
        # test_cli_configuration_error_panel.py.
        result = sbplus(*_LIST)

        assert result.exit_code == 2
        assert result.stderr.strip() == (
            "No credential configured. Run 'sbplus auth login' to get started."
        )
