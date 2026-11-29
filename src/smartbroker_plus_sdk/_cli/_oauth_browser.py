"""OAuth browser flow — spins a local HTTP server to receive the callback."""

import errno
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler
from typing import Optional
from urllib.parse import parse_qs, urlparse

import typer

from smartbroker_plus_sdk._cli._oauth_callback_server import OAuthCallbackServer
from smartbroker_plus_sdk._exceptions import AuthenticationError

_CALLBACK_TIMEOUT = 300.0
_MANUAL_OFFER_DELAY = 10.0
_SERVE_SLICE = 0.25
_LOOPBACK_HOSTS = frozenset(("127.0.0.1", "localhost", "::1"))
_OAUTH_CALLBACK_PARAMS = frozenset(("code", "error", "state"))
_NOT_FOUND = 404

_SUCCESS_PAGE = "Authentication successful! You can close this window."
_FAILURE_PAGE = "Authentication failed. You can close this window."
_STATE_MISMATCH = "State mismatch"
_NO_CODE = "No authorization code received"
_MANUAL_PROMPT = (
    "If your browser cannot reach this machine, paste the full callback URL"
    " from its address bar here"
)


class _CallbackOutcome:
    """First-resolution-wins handoff between the listener and the prompt."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.code: Optional[str] = None
        self.error: Optional[str] = None

    @property
    def resolved(self) -> bool:
        """Whether a code or an error has already been recorded."""
        return bool(self.code or self.error)

    def accept(self, code: Optional[str], error: Optional[str]) -> None:
        """Record the first outcome to arrive; later ones are discarded."""
        with self._lock:
            if self.resolved:
                return
            self.code = code
            self.error = error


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


def _resolve_callback_query(
    query: dict[str, list[str]],
    state: str,
) -> tuple[Optional[str], Optional[str]]:
    """Validate an OAuth callback query into a ``(code, error)`` pair.

    Applied identically to a callback the listener received and to one the
    user pasted: the server's ``error`` first, then the anti-CSRF state,
    then the code.

    Args:
        query: The parsed query string of the callback URL.
        state: The state this run advertised.

    Returns:
        The authorization code, or the reason it was refused.
    """
    reported_error = query.get("error")
    if reported_error:
        return None, reported_error[0]
    if query.get("state", [""])[0] != state:
        return None, _STATE_MISMATCH
    code_values = query.get("code")
    if code_values:
        return code_values[0], None
    return None, _NO_CODE


def _build_callback_handler(
    outcome: _CallbackOutcome,
    state: str,
    advertised_authority: str,
) -> type[BaseHTTPRequestHandler]:
    """Build the request handler that resolves *outcome* from the callback."""

    class _CallbackHandler(BaseHTTPRequestHandler):  # noqa: WPS338, WPS431

        def do_GET(self) -> None:  # noqa: N802
            query = parse_qs(urlparse(self.path).query)
            if not query.keys() & _OAUTH_CALLBACK_PARAMS:
                self.send_error(_NOT_FOUND)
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
            code, error = _resolve_callback_query(query, state)
            outcome.accept(code, error)
            self._send_html(_SUCCESS_PAGE if code else _FAILURE_PAGE)

        def _send_html(self, message: str) -> None:
            self.send_response(200)  # noqa: WPS432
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
        query = parse_qs(urlparse(pasted).query)
        if query.keys() & _OAUTH_CALLBACK_PARAMS:
            outcome.accept(*_resolve_callback_query(query, state))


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
    same either way.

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
        AuthenticationError: On state mismatch, timeout, authority
            mismatch, or an error response.
        OSError: If the redirect URI's port cannot be bound.
    """
    host, port, advertised_authority = _resolve_loopback_target(redirect_uri)
    outcome = _CallbackOutcome()
    callback_handler = _build_callback_handler(outcome, state, advertised_authority)
    server = _bind_callback_server(redirect_uri, callback_handler, host, port)

    webbrowser.open(auth_url)
    if interactive:
        threading.Thread(
            target=_offer_manual_entry,
            args=(outcome, state, manual, offer_delay),
            daemon=True,
        ).start()
    _serve_until_resolved(server, outcome, time.monotonic() + timeout)
    server.server_close()

    if outcome.error:
        raise AuthenticationError(outcome.error)
    if not outcome.code:
        raise AuthenticationError("Authorization timed out")
    return outcome.code
