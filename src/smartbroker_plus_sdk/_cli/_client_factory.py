"""Client factory — constructs SmartbrokerClient from cached tokens."""

import dataclasses
import time
from contextvars import ContextVar, Token
from functools import partial
from typing import Optional

import httpx
import typer

from smartbroker_plus_sdk import CachedToken
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._credential import (
    Credential,
    CredentialEntry,
    key_for,
)
from smartbroker_plus_sdk._cli._credential_gate import require_active_credential
from smartbroker_plus_sdk._cli._exceptions import CliConfigurationError
from smartbroker_plus_sdk._cli._session_end import near_end_notice
from smartbroker_plus_sdk._cli._credential_resolver import (
    build_file_cache,
    build_prefs_store,
    resolve_credential,
)
from smartbroker_plus_sdk._cli._environments import (
    AuthEndpoints,
    Environment,
    resolve_environment,
    resolve_custom_environment,
)
from smartbroker_plus_sdk._client import SmartbrokerClient
from smartbroker_plus_sdk._exceptions import AuthenticationError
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


_NO_STORED_ISSUER = (
    "No authorization server is stored for this credential."
    " Re-authenticate via 'auth login --env …' or 'auth login --auth-base-url …'."
)
_NO_CLIENT_SECRET = (
    "No client secret is cached for this credential."  # pragma: allowlist secret
)

_Session = tuple[SmartbrokerClient, CliContext, Credential]
_ActiveSession = Optional[_Session]
_active_session: ContextVar[_ActiveSession] = ContextVar(
    "_active_session", default=None
)


def _resolve_endpoints_or_raise(
    ctx: CliContext,
    credential: Credential,
) -> AuthEndpoints:
    if ctx.environment:
        return resolve_environment(
            Environment(ctx.environment),
            override_auth_base=ctx.auth_base_override or None,
        )
    if ctx.auth_base_override:
        return resolve_custom_environment(ctx.auth_base_override)
    prefs_store = build_prefs_store(ctx)
    key = key_for(credential)
    pref = prefs_store.load(key)
    if pref is not None:
        if pref.environment is not None:
            return resolve_environment(Environment(pref.environment))
        if pref.auth_base_override is not None:
            return resolve_custom_environment(pref.auth_base_override)
    raise CliConfigurationError(
        "No environment configured. Run 'sbplus auth login' first.",
    )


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


def make_client(ctx: CliContext) -> SmartbrokerClient:
    """Build an authenticated SmartbrokerClient from cached tokens.

    Args:
        ctx: The CLI context.

    Returns:
        A SmartbrokerClient seeded with cached tokens.

    Raises:
        AuthenticationError: If no cached token is available.
    """
    cache = require_active_credential(ctx)
    credential = resolve_credential(ctx)
    if credential is None:
        raise AuthenticationError(
            "[unreachable] credential resolved to None after active gate"
        )

    key = key_for(credential)
    cached = cache.load(key)
    if cached is None:
        raise AuthenticationError(
            "No cached credentials. Run 'sbplus auth login' first."
        )

    endpoints = _resolve_endpoints_or_raise(ctx, credential=credential)
    httpx_client = _build_cli_httpx_client(credential.base_url, ctx.timeout)
    client_secret = ctx.client_secret or cached.client_secret or ""
    client = SmartbrokerClient(
        base_url=credential.base_url,
        token_url=endpoints.token_url,
        client_id=credential.client_id,
        client_secret=client_secret,
        httpx_client=httpx_client,
    )
    now = time.time()
    client.set_credentials(
        access_token=cached.access_token,
        refresh_token=cached.refresh_token,
        expires_in=max(cached.expires_at - now, 0),
        refresh_expires_at=cached.refresh_expires_at,
    )
    _announce_near_end(client.refresh_expires_at, now)
    session = (client, ctx, credential)
    _active_session.set(session)
    client.register_credentials_hook(partial(_persist_rotation, session))
    return client


def _announce_near_end(expires_at: Optional[float], now: float) -> None:
    """Print the near-end notice to stderr; stdout stays the command's own."""
    notice = near_end_notice(expires_at, now)
    if notice is not None:
        typer.echo(notice, err=True)


def make_client_no_auth(
    credential: Credential,
    endpoints: AuthEndpoints,
    client_secret: str,
    timeout: float,
) -> SmartbrokerClient:
    """Build a SmartbrokerClient without loading cached tokens.

    Args:
        credential: The credential to authenticate as.
        endpoints: The authorization server that issues the credential.
        client_secret: The client secret to authenticate with.
        timeout: The HTTP timeout in seconds.

    Returns:
        A SmartbrokerClient without seeded tokens.
    """
    httpx_client = _build_cli_httpx_client(credential.base_url, timeout)
    return SmartbrokerClient(
        base_url=credential.base_url,
        token_url=endpoints.token_url,
        client_id=credential.client_id,
        client_secret=client_secret,
        httpx_client=httpx_client,
    )


def stored_endpoints(entry: CredentialEntry) -> AuthEndpoints:
    """Return the authorization server stored for ``entry``.

    Args:
        entry: The cached credential.

    Returns:
        The endpoints of the server that issued the credential.

    Raises:
        CliConfigurationError: If no server is stored for it.
    """
    if entry.environment:
        return resolve_environment(Environment(entry.environment))
    if entry.auth_base_override:
        return resolve_custom_environment(entry.auth_base_override)
    raise CliConfigurationError(_NO_STORED_ISSUER)


def make_cached_client(
    entry: CredentialEntry,
    token: CachedToken,
    *,
    supplied_secret: str,
    timeout: float,
) -> SmartbrokerClient:
    """Build a client for a cached credential, seeded with its cached pair.

    The one rule for where a cached credential's refresh token and secret
    may go: only to the authorization server stored for it. The selector
    globals (``--env``, ``--auth-base-url``) describe the command, not the
    credential, so they never stand in for a missing one.

    A supplied secret replaces the cached one for the active credential
    only, as it does for every authenticated command, so a rotated secret
    still works; it is never handed to another credential.

    Args:
        entry: The cached credential; ``is_active`` decides whether the
            supplied secret applies.
        token: The credential's cached token.
        supplied_secret: The secret given on the command line or in the
            environment, or an empty string.
        timeout: The HTTP timeout in seconds.

    Returns:
        A client at the credential's own authorization server, its bearer
        treated as expired.

    Raises:
        CliConfigurationError: If no client secret is known for ``entry``,
            or no authorization server is stored for it.
    """
    secret = token.client_secret
    if entry.is_active and supplied_secret:
        secret = supplied_secret
    if not secret:
        raise CliConfigurationError(_NO_CLIENT_SECRET)
    client = make_client_no_auth(
        Credential(base_url=entry.base_url, client_id=entry.client_id),
        stored_endpoints(entry),
        secret,
        timeout,
    )
    client.set_credentials(
        access_token=token.access_token,
        refresh_token=token.refresh_token,
        expires_in=0,
    )
    return client


def persist_tokens(
    client: SmartbrokerClient,
    ctx: CliContext,
    credential: Credential,
) -> None:
    """Persist current in-memory tokens back to the cache.

    While the client still holds the access token the cached row was seeded
    from, no token response has arrived since, so the row is kept as stored
    apart from the refresh token. Recomputing the access token's expiry from
    the client's monotonic clock would shift it a little on every run. The
    session end needs no such care: it is reseeded and read back as the same
    absolute instant.

    Args:
        client: The client whose tokens to persist.
        ctx: The CLI context.
        credential: The resolved credential.
    """
    snapshot = client._oauth.snapshot_tokens()
    access_token, refresh_token, expires_at = snapshot
    if not access_token or not refresh_token:
        return

    cache = build_file_cache(ctx)
    key = key_for(credential)
    secret = client._oauth._client_secret or None

    stored = cache.load(key)
    if stored is not None and stored.access_token == access_token:
        token = dataclasses.replace(
            stored, refresh_token=refresh_token, client_secret=secret
        )
    else:
        remaining_secs = (expires_at or 0) - time.monotonic()
        token = CachedToken(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_at=time.time() + max(remaining_secs, 0),
            refresh_expires_at=client.refresh_expires_at,
            client_secret=secret,
        )
    cache.save(key, token)


def _persist_rotation(
    session: _Session,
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
        session: The client, CLI context and credential to persist for.
        access_token: The access token that just became current.
        refresh_token: The refresh token that just became current.
        expires_in: Seconds until ``access_token`` expires.
    """
    persist_tokens(*session)
