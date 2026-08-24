"""2FA token resolver for CLI commands that require a pre-approved 2FA token."""

from typing import Callable, Optional

from smartbroker_plus_sdk._auth._token_cache._cached_token import CachedToken
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._credential import Credential, key_for
from smartbroker_plus_sdk._cli._credential_resolver import (
    build_active_store,
    build_file_cache,
)
from smartbroker_plus_sdk._cli._not_configured_error import NotConfiguredError
from smartbroker_plus_sdk._cli._refresh_bearer import refresh_bearer
from smartbroker_plus_sdk._models._auth import TokenStatus
from smartbroker_plus_sdk._two_factor_migration import TWO_FACTOR_ENABLED

TWO_FACTOR_MISSING_POINTER = (
    "No approved 2FA token. Run 'sbplus auth 2fa create --wait', then retry."
)


def resolve_two_factor_source(
    cli_ctx: CliContext,
    override: Optional[str],
) -> Optional[Callable[[str], str]]:
    """Return a callable that supplies a 2FA token ID to the HTTP transport.

    Ordering contract: a 2FA-gated command MUST call this resolver
    before ``make_client``. When the cached bearer is expired this
    resolver refreshes it in place and writes the renewed token to the
    cache; ``make_client`` then re-reads that cache entry to seed the
    client. A caller that builds the client first would seed the stale
    bearer — and, because the refresh rotates the refresh token, the
    client's own auto-refresh would later fire with an already-consumed
    refresh token and raise a spurious ``SessionInvalidError``.

    Once the vendor folds 2FA into the login flow there is no cached 2FA
    state left to consult, so the resolver returns ``None`` before it
    reads the active store or the token cache. An explicit ``--2fa-token``
    still wins: the operator asked for that token by name.

    Args:
        cli_ctx: The CLI context.
        override: Explicit token ID from ``--2fa-token``; skips cache lookup
            when provided.

    Returns:
        A callable ``(bearer_token: str) -> str`` returning the 2FA token
        ID, or ``None`` when the 2FA step is switched off and no explicit
        token was given.

    Raises:
        NotConfiguredError: When no override is given and no APPROVED 2FA token
            is found in the cache. Renders the fixed pointer message.
        SessionInvalidError: When the cached bearer is expired and the
            OAuth server rejects the refresh token during the in-place
            bearer refresh.
    """
    if override is not None:
        return lambda _: override
    if not TWO_FACTOR_ENABLED:
        return None

    store = build_active_store(cli_ctx)
    active = store.load()
    if active is None:
        raise NotConfiguredError(TWO_FACTOR_MISSING_POINTER)

    credential = Credential(base_url=active.base_url, client_id=active.client_id)
    cache = build_file_cache(cli_ctx)
    key = key_for(credential)
    cached: Optional[CachedToken] = cache.load(key)

    if cached is None:
        raise NotConfiguredError(TWO_FACTOR_MISSING_POINTER)

    two_factor = cached.two_factor
    if two_factor is None or two_factor.status != TokenStatus.APPROVED.value:
        raise NotConfiguredError(TWO_FACTOR_MISSING_POINTER)

    if cached.is_expired():
        refresh_bearer(cli_ctx, credential, cached, cache)

    token_id = two_factor.id
    return lambda _: token_id
