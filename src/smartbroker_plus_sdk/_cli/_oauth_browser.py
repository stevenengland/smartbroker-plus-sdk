"""OAuth browser flow — spins a local HTTP server to receive the callback."""

import webbrowser
from http.server import BaseHTTPRequestHandler
from time import monotonic
from typing import Optional
from urllib.parse import parse_qs, urlparse

from smartbroker_plus_sdk._cli._oauth_callback_server import OAuthCallbackServer
from smartbroker_plus_sdk._exceptions import AuthenticationError

_CALLBACK_TIMEOUT = 120.0
_LOOPBACK_HOSTS = frozenset(("127.0.0.1", "localhost", "::1"))
_OAUTH_CALLBACK_PARAMS = frozenset(("code", "error", "state"))
_NOT_FOUND = 404


def wait_for_authorization_code(  # noqa: WPS213, WPS231
    redirect_uri: str,
    state: str,
    auth_url: str,
    *,
    timeout: float = _CALLBACK_TIMEOUT,
) -> str:
    """Open the browser and wait for the OAuth2 callback with the auth code.

    Args:
        redirect_uri: The redirect URI (must be a loopback address).
        state: The OAuth2 state parameter for CSRF validation.
        auth_url: The full authorization URL to open in the browser.
        timeout: Maximum seconds to wait for the callback.

    Returns:
        The authorization code from the callback.

    Raises:
        AuthenticationError: On state mismatch, timeout, or error response.
    """
    parsed = urlparse(redirect_uri)
    host = parsed.hostname or "127.0.0.1"
    if host not in _LOOPBACK_HOSTS:
        raise AuthenticationError(
            f"redirect_uri host '{host}' is not a loopback address; "
            "expected 127.0.0.1, localhost, or ::1"
        )
    port = parsed.port or 8765  # noqa: WPS432
    callback_result: dict[str, Optional[str]] = {
        "auth_code": None,  # noqa: WPS226
        "auth_error": None,  # noqa: WPS226
    }

    class _CallbackHandler(BaseHTTPRequestHandler):  # noqa: WPS338, WPS431

        def do_GET(self) -> None:  # noqa: N802
            query = parse_qs(urlparse(self.path).query)
            if not query.keys() & _OAUTH_CALLBACK_PARAMS:
                self.send_error(_NOT_FOUND)
                return
            if query.get("error"):
                callback_result["auth_error"] = query["error"][0]
                self._send_html("Authentication failed. You can close this window.")
                return
            received_state = query.get("state", [""])[0]
            if received_state != state:
                callback_result["auth_error"] = "State mismatch"
                self._send_html("State mismatch. Authentication failed.")
                return
            code_values = query.get("code")
            if code_values:
                callback_result["auth_code"] = code_values[0]
                self._send_html(
                    "Authentication successful! You can close this window.",
                )
            else:
                callback_result["auth_error"] = "No authorization code received"
                self._send_html("No code received. Authentication failed.")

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

    server = OAuthCallbackServer((host, port), _CallbackHandler)

    webbrowser.open(auth_url)
    deadline = monotonic() + timeout
    while not (callback_result["auth_code"] or callback_result["auth_error"]):
        remaining = deadline - monotonic()
        if remaining <= 0:
            break
        server.timeout = remaining
        server.handle_request()
    server.server_close()

    if callback_result["auth_error"]:
        raise AuthenticationError(str(callback_result["auth_error"]))
    if not callback_result["auth_code"]:
        raise AuthenticationError("Authorization timed out")
    return callback_result["auth_code"]
