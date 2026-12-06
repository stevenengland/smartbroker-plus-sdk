"""Client factory — the only place the CLI builds a SmartbrokerClient."""

import dataclasses
import time
from contextlib import contextmanager
from contextvars import ContextVar, Token
from functools import partial
from typing import Callable, Iterator, NoReturn, Optional

import httpx
import typer

from smartbroker_plus_sdk._auth._token_cache._replace_outcome import (
    ReplaceOutcome,
)
from smartbroker_plus_sdk._cli._checked_target import check_target
from smartbroker_plus_sdk._cli._client_session import ClientSession
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._credential import Credential, key_for
from smartbroker_plus_sdk._cli._credential_cache import open_credential_cache
from smartbroker_plus_sdk._cli._credential_gate import require_active_credential
from smartbroker_plus_sdk._cli._login_destination import LoginDestination
from smartbroker_plus_sdk._cli._prepared_credential import (
    PreparedCredential,
    prepare_credential,
)
from smartbroker_plus_sdk._cli._secret_policy import SecretPolicy
from smartbroker_plus_sdk._cli._exceptions import CliConfigurationError
from smartbroker_plus_sdk._cli._session_end import near_end_notice
from smartbroker_plus_sdk._cli._credential_resolver import resolve_credential
from smartbroker_plus_sdk._cli._environments import AuthEndpoints
from smartbroker_plus_sdk._client import SmartbrokerClient
from smartbroker_plus_sdk._exceptions import AuthenticationError
from smartbroker_plus_sdk._models._auth import TokenResponse
from smartbroker_plus_sdk._transport._logging_transport import LoggingTransport


def _build_cli_httpx_client(base_url: str, timeout: float) -> httpx.Client:
    """Build the CLI-owned httpx.Client wrapped with LoggingTransport.

    Wire-dump output is emitted only when the appropriate logger level
    is active (configured by ``configure_cli_logging`` at ``-vv``+); the
    transport is otherwise a transparent pass-through.
    """
    return httpx.Client(
        base_url=base_url,
        timeout=timeout,
        transport=LoggingTransport(httpx.HTTPTransport()),
    )


_NO_CLIENT_SECRET = (
    "No client secret is cached for this credential."  # pragma: allowlist secret
)
_NO_CACHED_TOKEN = "No cached credentials. Run 'sbplus auth login' first."

_ActiveSession = Optional[ClientSession]
_active_session: ContextVar[_ActiveSession] = ContextVar(
    "_active_session", default=None
)
_resuming: ContextVar[bool] = ContextVar("_resuming", default=False)


def get_active_session() -> _ActiveSession:
    """Return the client session set by the most recent make_client call."""
    return _active_session.get()


def open_session_scope() -> Token[_ActiveSession]:
    """Start a command with no session of its own.

    A session left over from an earlier command in the same process would
    otherwise be persisted when this one exits, writing back a credential
    this command may just have removed.

    Returns:
        The token that :func:`close_session_scope` restores from.
    """
    return _active_session.set(None)


def close_session_scope(scope: Token[_ActiveSession]) -> None:
    """End the command's session and restore whatever enclosed it.

    Args:
        scope: The token :func:`open_session_scope` returned.
    """
    _active_session.reset(scope)


@contextmanager
def resume_session() -> Iterator[None]:
    """Run the block as the command's session, whose client make_client returns.

    A command retried after an automatic re-login acts as the credential
    that was just logged in again, with the pair that login returned.
    Resolving it afresh could pick another credential the active selection
    moved to, or a pair a concurrent login wrote under the same key, while
    the browser was open. Later commands resolve the active credential as
    usual. The error handler opens it for the command it retries.

    Yields:
        Nothing; the block runs the retry.
    """
    token = _resuming.set(True)
    try:
        yield
    finally:
        _resuming.reset(token)


def _resumed_session() -> _ActiveSession:
    """The command's session while :func:`resume_session` runs, else ``None``."""
    return _active_session.get() if _resuming.get() else None


def make_client(ctx: CliContext) -> SmartbrokerClient:
    """Build an authenticated SmartbrokerClient from cached tokens.

    Inside :func:`resume_session` it resolves nothing, opens no credential
    cache and reads no token row: it returns that session's client.
    Otherwise the credential is resolved from the cache as the command reads
    it, and the cache is migrated only once every refusal is behind, so a
    refused command leaves a cache an older ``sbplus`` wrote as it was.

    Args:
        ctx: The CLI context.

    Returns:
        A SmartbrokerClient seeded with cached tokens.

    Raises:
        AuthenticationError: If no cached token is available.
        CliConfigurationError: If a selector names another authorization
            server, or a supplied client secret is not the bound one.
    """
    resumed = _resumed_session()
    if resumed is not None:
        return _resumed_client(resumed)

    credentials = open_credential_cache(ctx)
    view = credentials.read()
    require_active_credential(view)
    read = view.read(key_for(resolve_credential(ctx, view)))
    if read.snapshot.token is None:
        _no_cached_token()

    target = check_target(ctx, read)
    # A missing server is reported before a secret refusal.
    target.require_issuer()
    prepared = (
        prepare_credential(ctx, target, SecretPolicy.REUSE_BOUND) or _no_cached_token()
    )
    stores = credentials.migrate(view, [prepared])
    client = _client_for(prepared, ctx.timeout)
    now = time.time()
    token = prepared.token
    client.set_credentials(
        access_token=token.access_token,
        refresh_token=token.refresh_token,
        expires_in=max(token.expires_at - now, 0),
        refresh_expires_at=token.refresh_expires_at,
    )
    _announce_near_end(client.refresh_expires_at, now)
    session = ClientSession(client, ctx, prepared, token.access_token, stores.tokens)
    _active_session.set(session)
    client.register_credentials_hook(partial(_persist_rotation, session))
    return client


def _no_cached_token() -> NoReturn:
    raise AuthenticationError(_NO_CACHED_TOKEN)


def _resumed_client(session: ClientSession) -> SmartbrokerClient:
    """The session's client, announcing an end its re-login first reported.

    The first attempt announced the end of the token it was prepared with.
    A login inside a still-open browser session keeps that end, so the
    notice is printed again only when it says something else.
    """
    client = session.client
    now = time.time()
    _announce_near_end(
        client.refresh_expires_at,
        now,
        announced=near_end_notice(session.prepared.token.refresh_expires_at, now),
    )
    return client


def _announce_near_end(
    expires_at: Optional[float], now: float, *, announced: Optional[str] = None
) -> None:
    """Print the near-end notice to stderr; stdout stays the command's own.

    A notice equal to ``announced``, one this command already printed, is
    not printed again.
    """
    notice = near_end_notice(expires_at, now)
    if notice is not None and notice != announced:
        typer.echo(notice, err=True)


def make_login_client(
    destination: LoginDestination, *, timeout: float
) -> SmartbrokerClient:
    """Build the client ``auth login``'s browser exchange runs with.

    Args:
        destination: The credential, its server and its secret.
        timeout: The HTTP timeout in seconds.

    Returns:
        A client at the destination's server, without seeded tokens.
    """
    return _build_client(
        destination.credential, destination.endpoints, destination.secret, timeout
    )


def make_cached_client(
    prepared: PreparedCredential, *, timeout: float
) -> SmartbrokerClient:
    """Build a client for a cached credential, seeded with its cached pair.

    The one rule for where a cached credential's refresh token and secret
    may go: only to the authorization server its token row binds. The selector
    globals (``--env``, ``--auth-base-url``) describe the command, not the
    credential, so they never stand in for a missing one.

    The secret is the one ``prepared`` carries: whatever the command's
    secret policy chose when the credential was prepared. That is the bound
    secret, or under ``ROTATE`` and ``LOGIN_TARGETED`` a supplied one the
    policy accepted; it is never read from the context here.

    Args:
        prepared: The cached credential, its token and its secret.
        timeout: The HTTP timeout in seconds.

    Returns:
        A client at the credential's own authorization server, its bearer
        treated as expired.

    Raises:
        CliConfigurationError: If no client secret is known for the
            credential, or its token row binds no authorization server.
    """
    if not prepared.secret:
        raise CliConfigurationError(_NO_CLIENT_SECRET)
    client = _client_for(prepared, timeout)
    client.set_credentials(
        access_token=prepared.token.access_token,
        refresh_token=prepared.token.refresh_token,
        expires_in=0,
    )
    return client


def _client_for(prepared: PreparedCredential, timeout: float) -> SmartbrokerClient:
    """Build an unseeded client for ``prepared`` at the server its row binds only."""
    target = prepared.target
    entry = target.entry
    return _build_client(
        Credential(base_url=entry.base_url, client_id=entry.client_id),
        target.require_issuer(),
        prepared.secret,
        timeout,
    )


def _build_client(
    credential: Credential,
    endpoints: AuthEndpoints,
    secret: str,
    timeout: float,
) -> SmartbrokerClient:
    """The one place a CLI client is built, and its secret passed as a string."""
    httpx_client = _build_cli_httpx_client(credential.base_url, timeout)
    return SmartbrokerClient(
        base_url=credential.base_url,
        token_url=endpoints.token_url,
        client_id=credential.client_id,
        client_secret=secret,
        httpx_client=httpx_client,
    )


def log_in_again(
    session: ClientSession,
    exchange: Callable[[SmartbrokerClient], TokenResponse],
) -> Optional[ReplaceOutcome]:
    """Log the session's credential in again and write the new pair once.

    ``exchange`` runs on a fresh client at the server the credential's row
    binds, one with no rotation hook, so the exchange itself writes nothing. The
    pair it returns is then seeded into the session's client, which seeding
    does not report to the hook, and persisted with one compare-and-replace
    over the row the session last saw. What that one write did is what the
    caller acts on: a row a logout removed during the exchange is never
    recreated, and a cache that cannot be written raises.

    Args:
        session: The session whose credential logs in again.
        exchange: Takes the client to exchange the code on and returns the
            token response.

    Returns:
        What the cache did with the new pair, as :func:`persist_tokens`
        reports it.
    """
    client = _client_for(session.prepared, session.ctx.timeout)
    token = exchange(client)
    session.client.set_credentials(
        access_token=token.access_token,
        refresh_token=token.refresh_token,
        expires_in=token.expires_in,
        refresh_expires_at=client.refresh_expires_at,
    )
    return persist_tokens(session)


def persist_tokens(session: ClientSession) -> Optional[ReplaceOutcome]:
    """Write the session's current tokens back to its cache row.

    Only a pair the session itself received is written, and only over the
    row it last saw. While the client still holds that access token nothing
    has changed, so the row is kept as stored: recomputing its expiry from
    the client's monotonic clock would shift it a little on every run. A row
    that holds another access token was written by a concurrent command,
    such as an ``auth refresh --rotate-client-secret`` that has already
    reported success, and writing over it would undo that; a row a logout
    removed stays removed. The check and the write are one locked step, so
    no writer can slip in between. A skipped write does not fail the
    command: its request has already completed, and the caller decides
    from the outcome what a skipped write means for it. The written row is
    derived from the one the session was prepared from, so it keeps that
    row's secret, server, environment and alias, a re-login's row included.

    Args:
        session: The session whose tokens to persist.

    Returns:
        What the cache did with the session's pair, or ``None`` when there
        was nothing to write: no pair, or the one the row was last seen to
        hold.
    """
    client = session.client
    access_token, refresh_token, expires_at = client._oauth.snapshot_tokens()
    if not access_token or not refresh_token:
        return None
    if access_token == session.seen_access_token:
        return None

    remaining_secs = (expires_at or 0) - time.monotonic()
    prepared = session.prepared
    outcome = session.tokens._replace_if(
        prepared.target.entry.cache_key,
        dataclasses.replace(
            prepared.token,
            access_token=access_token,
            refresh_token=refresh_token,
            expires_at=time.time() + max(remaining_secs, 0),
            refresh_expires_at=client.refresh_expires_at,
        ),
        expected_access_token=session.seen_access_token,
    )
    if outcome is ReplaceOutcome.SAVED:
        session.seen_access_token = access_token
    return outcome


def _persist_rotation(
    session: ClientSession,
    access_token: str,
    refresh_token: str,
    expires_in: float,
) -> None:
    """Write credentials the client just rotated into back to their cache row.

    Bound to one session by ``functools.partial`` and subscribed on that
    session's client, so a refresh the client performs implicitly in the
    middle of a command reaches the cache immediately, rather than waiting
    for the exit-time persist that a crash or an undecorated command never
    reaches.

    The rotated pair is already current on the client by the time the hook
    fires, and ``persist_tokens`` snapshots the client, so the notified
    values are not read here: taking that one route to the cache is what
    keeps the client secret intact.

    Args:
        session: The session to persist for.
        access_token: The access token that just became current.
        refresh_token: The refresh token that just became current.
        expires_in: Seconds until ``access_token`` expires.
    """
    persist_tokens(session)
