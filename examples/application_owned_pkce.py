"""Log in with the OAuth authorization-code flow and PKCE, then read.

The application owns the browser half of the flow: it registers and serves
the redirect URI, checks that the callback answers the request it sent, and
decides where the issued session is kept. The SDK owns the half that
follows: exchanging the code, refreshing, and signing every request. Here
the session goes to a file only its owner can read, which
``sync_quickstart.py`` and ``async_quickstart.py`` restore in a later
process. An async application logs in the same way and awaits
``exchange_authorization_code``.

The file holds live credentials in plain text. Keep it in a private
directory outside any checkout, and let one process use it at a time: a
whole-file replace stops a torn read, not two processes racing to rotate
the refresh token, and the owner-only mode bits mean nothing to Windows
ACLs. A session only restores against the environment that issued it, so
switch all three examples to ``Environment.PROD`` together once the
application is approved for production::

    mkdir -m 700 -p "$HOME/.smartbroker-example"
    EXAMPLE_CLIENT_ID=... EXAMPLE_REDIRECT_URI=... \\
    EXAMPLE_SESSION_FILE="$HOME/.smartbroker-example/session.json" \\
        python examples/application_owned_pkce.py
"""

import contextlib
import functools
import json
import os
import pathlib
import secrets
import sys
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import SplitResult, parse_qs, urlsplit

from smartbroker_plus_sdk import (
    AuthEndpoints,
    Environment,
    SmartbrokerClient,
    build_authorize_url,
    generate_code_challenge,
    generate_code_verifier,
    resolve_environment,
)

_ENCODING = "utf-8"


@dataclass(frozen=True)
class LoginRequest:
    """What the application keeps between the redirect and the callback.

    Attributes:
        authorize_url: Where to send the user's browser.
        redirect_uri: The registered redirect URI the authorize URL names.
        state: The value the callback must carry back.
        code_verifier: The PKCE secret the code exchange proves.
    """

    authorize_url: str
    redirect_uri: str
    state: str
    code_verifier: str


def start_login(
    endpoints: AuthEndpoints,
    *,
    client_id: str,
    redirect_uri: str,
) -> LoginRequest:
    """Build the authorize URL with a fresh PKCE pair and state.

    Args:
        endpoints: The environment's authorization and API endpoints.
        client_id: The application's OAuth client id.
        redirect_uri: The redirect URI the application registered.

    Returns:
        The URL to open, and what the callback is checked against.
    """
    verifier = generate_code_verifier()
    state = secrets.token_urlsafe()
    authorize_url = build_authorize_url(
        endpoints,
        client_id=client_id,
        redirect_uri=redirect_uri,
        code_challenge=generate_code_challenge(verifier),
        state=state,
    )
    return LoginRequest(
        authorize_url=authorize_url,
        redirect_uri=redirect_uri,
        state=state,
        code_verifier=verifier,
    )


def authorization_code(login: LoginRequest, callback_url: str) -> str:
    """Return the callback's code once the callback proves it answers ``login``.

    Args:
        login: What ``start_login`` returned for this flow.
        callback_url: The full URL the redirect handler received.

    Returns:
        The authorization code to exchange.

    Raises:
        ValueError: If the URL is not the redirect URI ``login`` named, a
            parameter repeats, the state is not the one sent, the
            authorization server reported an error, or no code came back.
    """
    received = _single_valued_query(login, callback_url)
    returned_state = received.get("state", "").encode(_ENCODING)
    if not secrets.compare_digest(returned_state, login.state.encode(_ENCODING)):
        raise ValueError("state mismatch: reject the callback")
    error = received.get("error")
    if error is not None:
        raise ValueError(f"authorization denied: {error}")
    code = received.get("code")
    if not code:
        raise ValueError("malformed callback: no code")
    return code


def _single_valued_query(login: LoginRequest, callback_url: str) -> dict[str, str]:
    callback = urlsplit(callback_url)
    expected = urlsplit(login.redirect_uri)
    if callback.fragment or _endpoint(callback) != _endpoint(expected):
        raise ValueError("malformed callback: not the redirect URI")
    query = parse_qs(callback.query, keep_blank_values=True)
    if any(len(given) > 1 for given in query.values()):
        raise ValueError("malformed callback: a parameter repeats")
    return {name: given[0] for name, given in query.items()}


def _endpoint(url: SplitResult) -> tuple[str, str, str]:
    return (url.scheme, url.netloc.lower(), url.path)


def finish_login(
    client: SmartbrokerClient,
    login: LoginRequest,
    *,
    callback_url: str,
    session_file: pathlib.Path,
) -> None:
    """Check the callback, exchange its code, keep the session, and read.

    Nothing reaches the authorization server until the callback passes
    every check in ``authorization_code``, and nothing is read until the
    session is saved.

    Args:
        client: The client that will hold the issued session.
        login: What ``start_login`` returned for this flow.
        callback_url: The full URL the redirect handler received.
        session_file: Where the application keeps the session.

    Raises:
        SystemExit: If the issued session could not be saved.
    """
    code = authorization_code(login, callback_url)
    unsaved: list[OSError] = []
    client.register_credentials_hook(
        functools.partial(
            _noting_failure,
            unsaved,
            functools.partial(_keep_session, client, session_file),
        )
    )
    client.exchange_authorization_code(
        code=code,
        redirect_uri=login.redirect_uri,
        code_verifier=login.code_verifier,
    )
    _exit_unless_saved(unsaved)
    portfolios = client.portfolios.get_portfolios()
    print(f"Logged in; {len(portfolios)} portfolio(s) reachable")


def _noting_failure(
    unsaved: list[OSError],
    keep: Callable[[str, str, float], None],
    access_token: str,
    refresh_token: str,
    expires_in: float,
) -> None:
    # The SDK logs and swallows what a credentials hook raises, so the hook
    # records the failure and the application decides what it means.
    try:
        keep(access_token, refresh_token, expires_in)
    except OSError as error:
        unsaved.append(error)
        return
    unsaved.clear()


def _keep_session(
    client: SmartbrokerClient,
    session_file: pathlib.Path,
    access_token: str,
    refresh_token: str,
    expires_in: float,
) -> None:
    session = {
        "access_token": access_token,
        "refresh_token": refresh_token,
        "access_expires_at": time.time() + expires_in,
        "session_ends_at": client.refresh_expires_at,
    }
    # mkstemp creates a fresh owner-only file under a name nobody can predict,
    # so a planted file or link at a fixed name is never written through.
    descriptor, pending = tempfile.mkstemp(
        dir=session_file.parent, prefix=f".{session_file.name}."
    )
    with contextlib.ExitStack() as cleanup:
        cleanup.callback(_discard, pending)
        with os.fdopen(descriptor, "w", encoding=_ENCODING) as stream:
            stream.write(json.dumps(session))
        os.replace(pending, session_file)


def _discard(path: str) -> None:
    with contextlib.suppress(FileNotFoundError):
        os.unlink(path)


def _exit_unless_saved(unsaved: list[OSError]) -> None:
    if unsaved:
        sys.exit(
            f"The session was not saved ({type(unsaved[-1]).__name__}); "
            "fix its directory and log in again with application_owned_pkce.py"
        )


def _run_from_environment() -> None:
    endpoints = resolve_environment(Environment.SAND)
    client_id = os.environ["EXAMPLE_CLIENT_ID"]
    login = start_login(
        endpoints,
        client_id=client_id,
        redirect_uri=os.environ["EXAMPLE_REDIRECT_URI"],
    )
    print(f"Open this URL in a browser:\n{login.authorize_url}")
    callback_url = input("Paste the URL your redirect handler received: ")
    with SmartbrokerClient(
        endpoints.api_base_url,
        endpoints.token_url,
        client_id=client_id,
        client_secret=os.environ.get("EXAMPLE_CLIENT_SECRET", ""),
    ) as client:
        finish_login(
            client,
            login,
            callback_url=callback_url,
            session_file=pathlib.Path(os.environ["EXAMPLE_SESSION_FILE"]),
        )


if __name__ == "__main__":
    _run_from_environment()
