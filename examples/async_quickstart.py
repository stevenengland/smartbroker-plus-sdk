"""Restore the stored session, keep it current, and read, asynchronously.

The async twin of ``sync_quickstart.py``: it picks up the session
``application_owned_pkce.py`` stored, tells the client when the session
ends, and writes back every pair the server issues, because a refresh
rotates the refresh token and the spent one cannot sign in again. The
credentials hook writes its file synchronously, which is fine for one small
file. Code that cannot use ``async with`` calls ``aclose()`` instead; a
client injected with ``httpx_client=`` stays the caller's to close. Run it
against the environment and the private session file the login used::

    EXAMPLE_CLIENT_ID=... \\
    EXAMPLE_SESSION_FILE="$HOME/.smartbroker-example/session.json" \\
        python examples/async_quickstart.py
"""

import asyncio
import contextlib
import functools
import json
import os
import pathlib
import sys
import tempfile
import time
from collections.abc import Callable

from smartbroker_plus_sdk import (
    AsyncSmartbrokerClient,
    Environment,
    resolve_environment,
)
from smartbroker_plus_sdk.exceptions import SmartbrokerApiError

_ENCODING = "utf-8"


async def main(client: AsyncSmartbrokerClient, session_file: pathlib.Path) -> None:
    """Restore the stored session into ``client`` and count its portfolios.

    Args:
        client: A client for the environment that issued the session.
        session_file: Where the application keeps the session.

    Raises:
        SystemExit: If a pair the server issued could not be saved; the
            stored refresh token is then spent.
    """
    _restore_session(client, session_file)
    unsaved: list[OSError] = []
    client.register_credentials_hook(
        functools.partial(
            _noting_failure,
            unsaved,
            functools.partial(_keep_session, client, session_file),
        )
    )
    try:
        portfolios = await client.portfolios.get_portfolios()
    except SmartbrokerApiError as error:
        outcome = f"The API refused the request: {type(error).__name__}"
    else:
        outcome = f"{len(portfolios)} portfolio(s) reachable"
    _exit_unless_saved(unsaved)
    print(outcome)


def _restore_session(
    client: AsyncSmartbrokerClient, session_file: pathlib.Path
) -> None:
    stored = json.loads(session_file.read_text(encoding=_ENCODING))
    client.set_credentials(
        access_token=stored["access_token"],
        refresh_token=stored["refresh_token"],
        expires_in=max(0, stored["access_expires_at"] - time.time()),
        refresh_expires_at=stored["session_ends_at"],
    )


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
    client: AsyncSmartbrokerClient,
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


async def _run_from_environment() -> None:
    endpoints = resolve_environment(Environment.SAND)
    async with AsyncSmartbrokerClient(
        endpoints.api_base_url,
        endpoints.token_url,
        client_id=os.environ["EXAMPLE_CLIENT_ID"],
        client_secret=os.environ.get("EXAMPLE_CLIENT_SECRET", ""),
    ) as client:
        await main(client, pathlib.Path(os.environ["EXAMPLE_SESSION_FILE"]))


if __name__ == "__main__":
    asyncio.run(_run_from_environment())
