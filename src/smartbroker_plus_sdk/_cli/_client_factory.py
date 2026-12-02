"""Client factory — constructs SmartbrokerClient from cached tokens."""

import dataclasses
import hmac
import time
from contextvars import ContextVar, Token
from functools import partial
from typing import Optional
from urllib.parse import urlsplit, urlunsplit

import httpx
import typer

from smartbroker_plus_sdk import CachedToken
from smartbroker_plus_sdk._auth._token_cache._replace_outcome import (
    ReplaceOutcome,
)
from smartbroker_plus_sdk._cli._client_session import ClientSession
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._credential import (
    Credential,
    CredentialEntry,
    display_long,
    entry_for,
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
    " Log in to it again with 'sbplus auth login', or with"
    " 'sbplus --auth-base-url <url> auth login' for a custom server."
)
_SELECTOR_CONFLICT = (
    "{credential} was issued by {stored}, but --env / --auth-base-url"
    " (or SMARTBROKER_ENV / SMARTBROKER_AUTH_BASE_URL) name {selected}."
    " This command would still run as that credential: unset the selector,"
    " or switch credentials with 'sbplus auth use <alias>'."
)
_NO_CLIENT_SECRET = (
    "No client secret is cached for this credential."  # pragma: allowlist secret
)
_SUPPLIED_SECRET_DIFFERS = (
    "The client secret given with --client-secret or SMARTBROKER_CLIENT_SECRET"
    " is not the one bound to {credential}."
)
_SUPPLIED_SECRET_UNBOUND = (
    "No client secret is cached for {credential}, so the one given with"
    " --client-secret or SMARTBROKER_CLIENT_SECRET is not bound to it."
)
_ROTATE_DIFFERS = (
    " Unset it to use the bound secret, or bind the new one with '{rotate}'."
)
_ROTATE_UNBOUND = " Bind it with '{rotate}'."
_DROP_SUPPLIED = (
    " Drop --client-secret or unset SMARTBROKER_CLIENT_SECRET for this command."
)
_INVALID_URL = "an invalid URL"
_ENCODING = "utf-8"
_ENCODE_ERRORS = "surrogatepass"

_ActiveSession = Optional[ClientSession]
_active_session: ContextVar[_ActiveSession] = ContextVar(
    "_active_session", default=None
)


def resolve_endpoints(
    ctx: CliContext,
    credential: Credential,
) -> AuthEndpoints:
    """Return the authorization server ``credential`` was issued by.

    Args:
        ctx: The CLI context, carrying the selectors.
        credential: The credential the command runs as.

    Returns:
        The stored server's endpoints.

    Raises:
        CliConfigurationError: If no server is stored for ``credential``,
            or a selector names another one.
    """
    return _checked_endpoints(ctx, _entry_of(ctx, credential))


def _checked_endpoints(ctx: CliContext, entry: CredentialEntry) -> AuthEndpoints:
    stored = stored_endpoints(entry)
    reject_selector_conflict(ctx, entry)
    return stored


def reject_selector_conflict(ctx: CliContext, entry: CredentialEntry) -> None:
    """Refuse a selector that names another server than ``entry``'s own.

    The selectors choose a server for ``auth login``. A command acting on a
    cached credential may only be given ones that agree with the stored
    server, compared as resolved servers: one naming another server is
    refused before any request or store change rather than ignored, because
    whoever set it believes the command acts there. With no stored server
    there is nothing to compare, so nothing is refused here.

    Args:
        ctx: The CLI context, carrying the selectors.
        entry: The cached credential the command acts on.

    Raises:
        CliConfigurationError: If a selector names another server.
    """
    stored = _issuer_of(entry)
    selected = _selected_endpoints(ctx)
    if stored is None or selected is None or selected.auth_url == stored.auth_url:
        return
    raise CliConfigurationError(
        _SELECTOR_CONFLICT.format(
            credential=_shown(entry),
            stored=_shown_url(stored.auth_url),
            selected=_shown_url(selected.auth_url),
        )
    )


def _entry_of(ctx: CliContext, credential: Credential) -> CredentialEntry:
    key = key_for(credential)
    return entry_for(key, build_prefs_store(ctx).load(key), None)


def bound_secret(
    entry: CredentialEntry,
    *,
    supplied: str,
    cached: Optional[str],
    offer_rotation: bool = True,
) -> str:
    """Return the client secret a command that binds none authenticates with.

    A secret is bound to a credential only by a command that names it
    (``auth login``, ``auth refresh --rotate-client-secret``). Every other
    command uses the cached one. A supplied secret may only repeat it: one
    that differs, or one for a credential with no cached secret, is refused
    rather than ignored, because whoever exported it believes it is used.

    The refusal suggests binding the supplied secret only where that can
    work: the caller offers it, and the credential has an alias and a stored
    authorization server for ``auth refresh`` to reach. Otherwise it tells
    the operator to drop the supplied secret. It never shows a secret.

    Args:
        entry: The credential the command runs as.
        supplied: The secret given on the command line or in the
            environment, or an empty string.
        cached: The secret cached for ``entry``, if any.
        offer_rotation: Whether binding a new secret is advice that fits
            the command; ``auth logout`` passes ``False``.

    Returns:
        The cached secret, or an empty string when none is cached or
        supplied.

    Raises:
        CliConfigurationError: If a supplied secret is not the cached one.
    """
    if not supplied:
        return cached or ""
    if cached and _same_secret(supplied, cached):
        return cached
    raise CliConfigurationError(
        _secret_refusal(
            entry,
            differs=bool(cached),
            offer_rotation=offer_rotation and _can_rotate(entry),
        )
    )


def _same_secret(supplied: str, cached: str) -> bool:
    """Compare in constant time; an undecodable exported byte cannot raise."""
    return hmac.compare_digest(
        supplied.encode(_ENCODING, _ENCODE_ERRORS),
        cached.encode(_ENCODING, _ENCODE_ERRORS),
    )


def _can_rotate(entry: CredentialEntry) -> bool:
    """Whether ``auth refresh <alias> --rotate-client-secret`` can reach it."""
    return bool(entry.alias) and _issuer_of(entry) is not None


def _secret_refusal(
    entry: CredentialEntry, *, differs: bool, offer_rotation: bool
) -> str:
    template = _SUPPLIED_SECRET_DIFFERS if differs else _SUPPLIED_SECRET_UNBOUND
    message = template.format(credential=_shown(entry))
    if not offer_rotation:
        return f"{message}{_DROP_SUPPLIED}"
    hint = _ROTATE_DIFFERS if differs else _ROTATE_UNBOUND
    rotate = f"sbplus auth refresh {entry.alias} --rotate-client-secret"
    return f"{message}{hint.format(rotate=rotate)}"


def _shown(entry: CredentialEntry) -> str:
    return display_long(dataclasses.replace(entry, base_url=_shown_url(entry.base_url)))


def _shown_url(url: str) -> str:
    """Scheme, host and path only: userinfo, query and fragment can hold secrets."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return _INVALID_URL
    host = parts.netloc.rpartition("@")[2]
    if not parts.scheme or not host:
        return _INVALID_URL
    return urlunsplit((parts.scheme, host, parts.path, "", ""))


def _selected_endpoints(ctx: CliContext) -> Optional[AuthEndpoints]:
    if ctx.environment:
        return resolve_environment(
            Environment(ctx.environment),
            override_auth_base=ctx.auth_base_override or None,
        )
    if ctx.auth_base_override:
        return resolve_custom_environment(ctx.auth_base_override)
    return None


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
        CliConfigurationError: If a selector names another authorization
            server, or a supplied client secret is not the bound one.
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

    entry = _entry_of(ctx, credential)
    endpoints = _checked_endpoints(ctx, entry)
    client_secret = bound_secret(
        entry, supplied=ctx.client_secret, cached=cached.client_secret
    )
    client = make_client_no_auth(credential, endpoints, client_secret, ctx.timeout)
    now = time.time()
    client.set_credentials(
        access_token=cached.access_token,
        refresh_token=cached.refresh_token,
        expires_in=max(cached.expires_at - now, 0),
        refresh_expires_at=cached.refresh_expires_at,
    )
    _announce_near_end(client.refresh_expires_at, now)
    session = ClientSession(client, ctx, credential, cached.access_token)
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
    stored = _issuer_of(entry)
    if stored is None:
        raise CliConfigurationError(_NO_STORED_ISSUER)
    return stored


def _issuer_of(entry: CredentialEntry) -> Optional[AuthEndpoints]:
    if entry.environment:
        return resolve_environment(Environment(entry.environment))
    if entry.auth_base_override:
        return resolve_custom_environment(entry.auth_base_override)
    return None


def make_cached_client(
    entry: CredentialEntry,
    token: CachedToken,
    *,
    client_secret: str,
    timeout: float,
) -> SmartbrokerClient:
    """Build a client for a cached credential, seeded with its cached pair.

    The one rule for where a cached credential's refresh token and secret
    may go: only to the authorization server stored for it. The selector
    globals (``--env``, ``--auth-base-url``) describe the command, not the
    credential, so they never stand in for a missing one.

    Which secret goes there is the caller's decision, never a supplied
    secret by default: :func:`bound_secret` for a command that binds none,
    the new secret for ``auth refresh --rotate-client-secret``, and its own
    choice for ``auth login``.

    Args:
        entry: The cached credential.
        token: The credential's cached token.
        client_secret: The secret to authenticate with, or an empty string
            when none is known.
        timeout: The HTTP timeout in seconds.

    Returns:
        A client at the credential's own authorization server, its bearer
        treated as expired.

    Raises:
        CliConfigurationError: If no client secret is known for ``entry``,
            or no authorization server is stored for it.
    """
    if not client_secret:
        raise CliConfigurationError(_NO_CLIENT_SECRET)
    client = make_client_no_auth(
        Credential(base_url=entry.base_url, client_id=entry.client_id),
        stored_endpoints(entry),
        client_secret,
        timeout,
    )
    client.set_credentials(
        access_token=token.access_token,
        refresh_token=token.refresh_token,
        expires_in=0,
    )
    return client


def persist_tokens(session: ClientSession) -> None:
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
    command: its request has already completed.

    Args:
        session: The session whose tokens to persist.
    """
    client = session.client
    access_token, refresh_token, expires_at = client._oauth.snapshot_tokens()
    if not access_token or not refresh_token:
        return
    if access_token == session.seen_access_token:
        return

    remaining_secs = (expires_at or 0) - time.monotonic()
    outcome = build_file_cache(session.ctx)._replace_if(
        key_for(session.credential),
        CachedToken(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_at=time.time() + max(remaining_secs, 0),
            refresh_expires_at=client.refresh_expires_at,
            client_secret=client._oauth._client_secret or None,
        ),
        expected_access_token=session.seen_access_token,
    )
    if outcome is ReplaceOutcome.SAVED:
        session.seen_access_token = access_token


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
