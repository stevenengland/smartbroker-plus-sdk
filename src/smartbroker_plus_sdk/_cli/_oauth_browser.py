"""OAuth browser flow — spins a local HTTP server to receive the callback."""

import errno
import io
import secrets
import threading
import time
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
from typing import Optional
from urllib.parse import parse_qs, urlparse

import typer
from rich.console import Console

from smartbroker_plus_sdk._cli._cuttable_reader import CuttableReader
from smartbroker_plus_sdk._cli._oauth_callback_server import OAuthCallbackServer
from smartbroker_plus_sdk._exceptions import AuthenticationError

_CALLBACK_TIMEOUT = 300.0
_MANUAL_OFFER_DELAY = 10.0
_SERVE_SLICE = 0.25
# A browser sends its request as soon as it connects; the listener serves one
# connection at a time, so a silent or slow one must not hold it for long.
_REQUEST_BUDGET = 5.0
_LOOPBACK_HOSTS = frozenset(("127.0.0.1", "localhost", "::1"))
_OAUTH_CALLBACK_PARAMS = frozenset(("code", "error", "state"))
_NOT_FOUND = 404

_SUCCESS_PAGE = "Authentication successful! You can close this window."
_FAILURE_PAGE = "Authentication failed. You can close this window."
_IGNORED_PAGE = (
    "This callback does not belong to the login in progress and was ignored."
)
_IGNORED_NOTICE = (
    "[dim]Ignored a callback that does not carry this login's state;"
    " still waiting for the browser.[/dim]"
)
_STATE_MISMATCH = "State mismatch"
_REPEATED_PARAMETER = "Malformed callback: a parameter repeats"
_SINGLE_VALUED = ("code", "error")
_ENCODING = "utf-8"
_SURROGATE_SAFE = "surrogatepass"
_NO_CODE = "No authorization code received"
_NOT_A_URL = (
    "[yellow]That could not be read as a URL; paste the full callback URL"
    " from the address bar.[/yellow]"
)
_MANUAL_PROMPT = (
    "If your browser cannot reach this machine, paste the full callback URL"
    " from its address bar here"
)

_err = Console(stderr=True)

_Query = dict[str, list[str]]
_Answer = tuple[Optional[str], Optional[str]]


class _CallbackOutcome:
    """First-resolution-wins handoff between the listener and the prompt.

    Nothing is accepted once *deadline* has passed, so a callback whose
    reading ran past it cannot resolve a login that has already timed out.
    """

    def __init__(self, deadline: float) -> None:
        self._lock = threading.Lock()
        self._deadline = deadline
        self.code: Optional[str] = None
        self.error: Optional[str] = None

    @property
    def resolved(self) -> bool:
        """Whether a code or an error has already been recorded."""
        return bool(self.code or self.error)

    def accept(self, code: Optional[str], error: Optional[str]) -> bool:
        """Record the first outcome to arrive in time; discard any other.

        Returns:
            Whether this outcome was the one recorded.
        """
        with self._lock:
            if self.resolved or time.monotonic() >= self._deadline:
                return False
            self.code = code
            self.error = error
            return True


def _authority_mismatch_message(advertised: str, observed: str) -> str:
    """Explain that the callback reached an authority the flow never advertised.

    The observed authority is never adopted for the exchange: the
    authorization server recorded the advertised redirect URI, so a code
    issued against it cannot be redeemed under any other authority.

    Args:
        advertised: The authority of the redirect URI the flow sent.
        observed: The authority the callback request actually carried.

    Returns:
        The message to abort the flow with.
    """
    return (
        f"Callback arrived at '{observed}' but the flow advertised"
        f" '{advertised}'. The authorization server issued the code against"
        " the advertised redirect URI, so it cannot be redeemed here."
        " Point --redirect-uri at an address your browser can reach."
    )


def _carries_state(query: _Query, state: str) -> bool:
    """Whether a callback query carries the state this run advertised.

    Only the authorization server, redirecting the browser this run
    opened, sends the state back, so a query without it was not sent in
    answer to this login. A repeated ``state`` is no answer either: which
    value counts would be the sender's choice. Compared in constant time,
    as bytes that any string encodes to, so a value outside ASCII, a lone
    surrogate included, is a mismatch rather than an error.

    Args:
        query: The parsed query string of the callback URL.
        state: The state this run advertised.

    Returns:
        True when the query carries exactly one ``state``, equal to *state*.
    """
    received = query.get("state", [])
    if len(received) != 1:
        return False
    return secrets.compare_digest(
        received[0].encode(_ENCODING, _SURROGATE_SAFE),
        state.encode(_ENCODING, _SURROGATE_SAFE),
    )


def _callback_query(url: str) -> Optional[_Query]:
    """Parse the query of a callback *url*, or ``None`` when it does not parse.

    Blank values are kept, so a parameter given twice counts as a repeat
    even when one of its values is empty. A URL the parser refuses is
    reported as ``None`` rather than raised: some of those errors quote
    the URL, and it is text a page chose.
    """
    try:
        return parse_qs(urlparse(url).query, keep_blank_values=True)
    except ValueError:
        return None


def _is_callback(query: _Query) -> bool:
    """Whether *query* gives any OAuth callback parameter a non-blank value."""
    given = (query.get(name, ()) for name in _OAUTH_CALLBACK_PARAMS)
    return any(any(occurrences) for occurrences in given)


def _repeats_a_single_valued_parameter(query: _Query) -> bool:
    given = (query.get(name, ()) for name in _SINGLE_VALUED)
    return any(len(occurrences) > 1 for occurrences in given)


def _resolve_answer(query: _Query) -> _Answer:
    """Read a ``(code, error)`` pair from a callback query that carries the state.

    Callers check :func:`_carries_state` first, each in the order its own
    path needs, so nothing here is believed before the state proves the
    query answers this run. A ``code`` or ``error`` given twice is not
    believed at all; a blank one counts as absent.

    Args:
        query: The parsed query string of the callback URL.

    Returns:
        The authorization code, or the reason it was refused.
    """
    if _repeats_a_single_valued_parameter(query):
        return None, _REPEATED_PARAMETER
    reported_error = query.get("error", [""])[0]
    if reported_error:
        return None, reported_error
    code = query.get("code", [""])[0]
    if code:
        return code, None
    return None, _NO_CODE


def _request_budget(deadline: float) -> float:
    """How long one connection may take to send its request.

    Briefly, and not past *deadline*; never less than a serve slice, so a
    request that connects just as the deadline passes is still read rather
    than dropped unread. Whatever it carries then is refused by
    :meth:`_CallbackOutcome.accept`.
    """
    return min(_REQUEST_BUDGET, max(deadline - time.monotonic(), _SERVE_SLICE))


def _build_callback_handler(
    outcome: _CallbackOutcome,
    state: str,
    advertised_authority: str,
    deadline: float,
) -> type[BaseHTTPRequestHandler]:
    """Build the request handler that resolves *outcome* from the callback.

    Only a callback carrying *state* reaches *outcome*. Any other request
    with OAuth parameters is answered ``400`` and the wait goes on: the
    listener cannot tell who sent it, and a page open in the same browser
    must not be able to end the login. The first one is noted on stderr,
    in words of our own, so an operator whose callback is ignored learns
    why the wait goes on. A request target that does not parse is answered
    ``400`` too, quoting nothing of it. Each connection is cut off once
    :func:`_request_budget` has passed since it was accepted, however it
    spends that time, so neither a silent nor a slow one can hold the
    listener past *deadline* for long.
    """
    noticed = threading.Event()

    class _CallbackHandler(BaseHTTPRequestHandler):  # noqa: WPS338, WPS431

        def setup(self) -> None:
            super().setup()
            self._cut_off = threading.Event()
            self.rfile.close()
            self.rfile = io.BufferedReader(
                CuttableReader(self.connection, self._cut_off, _SERVE_SLICE)
            )
            self._watchdog = threading.Timer(
                _request_budget(deadline), self._cut_off.set
            )
            self._watchdog.daemon = True
            self._watchdog.start()

        def finish(self) -> None:
            self._watchdog.cancel()
            super().finish()

        def do_GET(self) -> None:  # noqa: N802
            if self._cut_off.is_set():
                return
            query = _callback_query(self.path)
            if query is None:
                self.send_error(HTTPStatus.BAD_REQUEST)
                return
            if not _is_callback(query):
                self.send_error(_NOT_FOUND)
                return
            if not _carries_state(query, state):
                self._ignore()
                return
            observed_authority = self.headers.get("Host", "")
            if observed_authority and observed_authority != advertised_authority:
                outcome.accept(
                    None,
                    _authority_mismatch_message(
                        advertised_authority, observed_authority
                    ),
                )
                self._send_html(_FAILURE_PAGE)
                return
            code, error = _resolve_answer(query)
            accepted = outcome.accept(code, error)
            self._send_html(_SUCCESS_PAGE if accepted and code else _FAILURE_PAGE)

        def _ignore(self) -> None:
            if not noticed.is_set():
                noticed.set()
                _err.print(_IGNORED_NOTICE)
            self._send_html(_IGNORED_PAGE, HTTPStatus.BAD_REQUEST)

        def _send_html(self, message: str, status: HTTPStatus = HTTPStatus.OK) -> None:
            self.send_response(status)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            body = f"<html><body><p>{message}</p></body></html>"
            self.wfile.write(body.encode("utf-8"))

        def log_message(
            self,
            format: str,
            *args: object,
        ) -> None:
            """Silence default HTTP server logging."""

    return _CallbackHandler


def _wait_out_offer_delay(outcome: _CallbackOutcome, delay: float) -> None:
    """Sleep in slices until *delay* elapses or the flow resolves."""
    wake_at = time.monotonic() + delay
    while time.monotonic() < wake_at and not outcome.resolved:
        remaining = wake_at - time.monotonic()
        time.sleep(max(0, min(_SERVE_SLICE, remaining)))


def _offer_manual_entry(
    outcome: _CallbackOutcome,
    state: str,
    at_once: bool,
    delay: float,
) -> None:
    """Prompt for a pasted callback URL until one parses or the flow resolves.

    Runs on a daemon worker so that a callback delivered to the listener
    can win while the prompt is still unanswered.

    Args:
        outcome: The shared first-resolution-wins handoff.
        state: The state this run advertised.
        at_once: Prompt immediately instead of waiting out *delay*.
        delay: Seconds to give the browser before offering the prompt.
    """
    if not at_once:
        _wait_out_offer_delay(outcome, delay)
    while not outcome.resolved:
        pasted = typer.prompt(_MANUAL_PROMPT, default="", show_default=False)
        query = _callback_query(pasted)
        if query is None:
            _err.print(_NOT_A_URL)
        elif _is_callback(query):
            outcome.accept(*_judge_pasted(query, state))


def _judge_pasted(query: _Query, state: str) -> _Answer:
    """Judge a pasted callback: its state first, then what it answers."""
    if _carries_state(query, state):
        return _resolve_answer(query)
    return None, _STATE_MISMATCH


def _serve_until_resolved(
    server: OAuthCallbackServer,
    outcome: _CallbackOutcome,
    deadline: float,
) -> None:
    """Answer callback requests in slices until resolved or out of time."""
    while not outcome.resolved:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return
        server.timeout = min(remaining, _SERVE_SLICE)
        server.handle_request()


def _resolve_loopback_target(redirect_uri: str) -> tuple[str, int, str]:
    """Split *redirect_uri* into the host, port and authority to serve on.

    The port is never substituted: each environment registers its own
    loopback URI with its authorization server, so serving on a port the
    URI does not name would answer a callback that never arrives.

    Raises:
        AuthenticationError: If the redirect URI is not a loopback address,
            or names no port.
    """
    parsed = urlparse(redirect_uri)
    host = parsed.hostname or "127.0.0.1"
    if host not in _LOOPBACK_HOSTS:
        raise AuthenticationError(
            f"redirect_uri host '{host}' is not a loopback address; "
            "expected 127.0.0.1, localhost, or ::1"
        )
    if parsed.port is None:
        raise AuthenticationError(
            f"redirect_uri '{redirect_uri}' names no port; "
            "the callback server has no port of its own to fall back on"
        )
    return host, parsed.port, parsed.netloc


def _bind_failure_message(port: int, redirect_uri: str, reason: OSError) -> str:
    remedy = "free it, or pass" if reason.errno == errno.EADDRINUSE else "pass"
    return (
        f"Cannot listen for the login callback on port {port}"
        f" ({reason.strerror or reason}). The redirect URI {redirect_uri}"
        f" needs that port; {remedy} --redirect-uri (or set"
        " SMARTBROKER_REDIRECT_URI) to a loopback URI on a free port that"
        " your authorization server accepts."
    )


def _bind_callback_server(
    redirect_uri: str,
    callback_handler: type[BaseHTTPRequestHandler],
    host: str,
    port: int,
) -> OAuthCallbackServer:
    """Bind the callback listener, naming the port and its override on failure.

    Raises:
        OSError: If the port cannot be bound; the message names the port,
            the redirect URI and how to choose another.
    """
    try:
        return OAuthCallbackServer((host, port), callback_handler)
    except OSError as exc:
        raise OSError(_bind_failure_message(port, redirect_uri, exc)) from exc


def wait_for_authorization_code(
    redirect_uri: str,
    state: str,
    auth_url: str,
    *,
    timeout: float = _CALLBACK_TIMEOUT,
    manual: bool = False,
    interactive: bool = False,
    offer_delay: float = _MANUAL_OFFER_DELAY,
) -> str:
    """Open the browser and wait for the OAuth2 callback with the auth code.

    The listener and — when offered — the manual-entry prompt run
    concurrently: whichever resolves first wins, and the deadline is the
    same either way. Both judge a callback by its state first. The listener
    ignores one that does not carry *state* and keeps waiting; a pasted URL
    without it is refused, since the operator pasted it and acts on the
    answer.

    Args:
        redirect_uri: The redirect URI (must be a loopback address).
        state: The OAuth2 state parameter for CSRF validation.
        auth_url: The full authorization URL to open in the browser.
        timeout: Maximum seconds to wait for the callback.
        manual: Prompt straight away rather than waiting out the offer
            delay. Only consulted when *interactive* permits a prompt.
        interactive: Whether this run may prompt at all. It is the sole
            authority: when it is False no prompt is started, whatever
            *manual* says.
        offer_delay: Seconds to let the browser deliver the callback
            before the prompt is offered. Ignored when *manual* is set.

    Returns:
        The authorization code from the callback.

    Raises:
        AuthenticationError: On a pasted URL whose state does not match,
            timeout, authority mismatch, or an error response.
        OSError: If the redirect URI's port cannot be bound.
    """
    host, port, advertised_authority = _resolve_loopback_target(redirect_uri)
    deadline = time.monotonic() + timeout
    outcome = _CallbackOutcome(deadline)
    callback_handler = _build_callback_handler(
        outcome, state, advertised_authority, deadline
    )
    server = _bind_callback_server(redirect_uri, callback_handler, host, port)

    webbrowser.open(auth_url)
    if interactive:
        threading.Thread(
            target=_offer_manual_entry,
            args=(outcome, state, manual, offer_delay),
            daemon=True,
        ).start()
    _serve_until_resolved(server, outcome, deadline)
    server.server_close()

    if outcome.error:
        raise AuthenticationError(outcome.error)
    if not outcome.code:
        raise AuthenticationError("Authorization timed out")
    return outcome.code
