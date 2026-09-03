"""Client factory — constructs SmartbrokerClient from cached tokens."""

import time
from contextvars import ContextVar
from functools import partial
from typing import Callable, Optional

import httpx

from smartbroker_plus_sdk import CachedToken
from smartbroker_plus_sdk._auth._two_factor_token_source import TwoFactorTokenSource
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._credential import Credential, key_for
from smartbroker_plus_sdk._cli._credential_gate import require_active_credential
from smartbroker_plus_sdk._cli._exceptions import CliConfigurationError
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
from smartbroker_plus_sdk._two_factor_migration import TWO_FACTOR_ENABLED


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


def clear_active_session() -> None:
    """Forget the most recent client session so post-command persist is a no-op.

    Used by ``auth logout`` after deleting the cache row — otherwise the
    ``cli_error_handler`` ``finally`` block would re-persist the in-memory
    tokens and resurrect the row we just deleted.
    """
    _active_session.set(None)


def make_client(
    ctx: CliContext,
    two_factor_source: Optional[Callable[[str], str]] = None,
) -> SmartbrokerClient:
    """Build an authenticated SmartbrokerClient from cached tokens.

    Args:
        ctx: The CLI context.
        two_factor_source: Optional callable ``(bearer_token) -> token_id`` that
            overrides the default cache-first ``TwoFactorTokenSource``. When
            ``None`` the default source is used, unless the 2FA step is
            switched off — then the client is left without a source at all.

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
        api_key=ctx.api_key,
        client_id=credential.client_id,
        client_secret=client_secret,
        httpx_client=httpx_client,
    )
    remaining = cached.expires_at - time.time()
    client.set_credentials(
        access_token=cached.access_token,
        refresh_token=cached.refresh_token,
        expires_in=max(remaining, 0),
    )
    if two_factor_source:
        client.set_two_factor_source(two_factor_source)
    elif TWO_FACTOR_ENABLED:
        tfs = TwoFactorTokenSource(client.two_factor, cache, key)
        client.set_two_factor_source(tfs.get)
    session = (client, ctx, credential)
    _active_session.set(session)
    client.register_credentials_hook(partial(_persist_rotation, session))
    return client


def make_client_no_auth(ctx: CliContext, credential: Credential) -> SmartbrokerClient:
    """Build a SmartbrokerClient without loading cached tokens.

    Args:
        ctx: The CLI context.
        credential: The resolved credential configuration.

    Returns:
        A SmartbrokerClient without seeded tokens.
    """
    endpoints = _resolve_endpoints_or_raise(ctx, credential=credential)
    httpx_client = _build_cli_httpx_client(credential.base_url, ctx.timeout)
    return SmartbrokerClient(
        base_url=credential.base_url,
        token_url=endpoints.token_url,
        api_key=ctx.api_key,
        client_id=credential.client_id,
        client_secret=ctx.client_secret,
        httpx_client=httpx_client,
    )


def rebuild_cached_token(
    previous: Optional[CachedToken],
    *,
    access_token: str,
    refresh_token: str,
    expires_at: float,
    client_secret: Optional[str],
) -> CachedToken:
    """Assemble a CachedToken for a freshly-refreshed bearer.

    The renewed bearer fields and ``client_secret`` come from the
    caller; the nested ``two_factor`` snapshot is carried over from
    ``previous`` when present. Both refresh-and-persist paths
    (``refresh_bearer`` and ``persist_tokens``) funnel through here so
    they cannot drift if ``CachedToken`` gains a nested field.

    Args:
        previous: The cache entry being replaced, or ``None`` when no
            prior entry exists. Only its ``two_factor`` field is reused.
        access_token: The renewed access token.
        refresh_token: The renewed refresh token.
        expires_at: Wall-clock expiry of the renewed access token.
        client_secret: The OAuth client secret to persist, or ``None``.

    Returns:
        A new ``CachedToken`` ready to be saved.
    """
    return CachedToken(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_at=expires_at,
        client_secret=client_secret,
        two_factor=None if previous is None else previous.two_factor,
    )


def persist_tokens(
    client: SmartbrokerClient,
    ctx: CliContext,
    credential: Credential,
) -> None:
    """Persist current in-memory tokens back to the cache.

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

    remaining_secs = (expires_at or 0) - time.monotonic()
    wall_clock_expires = time.time() + max(remaining_secs, 0)
    existing = cache.load(key)
    token = rebuild_cached_token(
        existing,
        access_token=access_token,
        refresh_token=refresh_token,
        expires_at=wall_clock_expires,
        client_secret=client._oauth._client_secret or None,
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
    keeps the client secret and the nested 2FA snapshot intact.

    Args:
        session: The client, CLI context and credential to persist for.
        access_token: The access token that just became current.
        refresh_token: The refresh token that just became current.
        expires_in: Seconds until ``access_token`` expires.
    """
    persist_tokens(*session)
