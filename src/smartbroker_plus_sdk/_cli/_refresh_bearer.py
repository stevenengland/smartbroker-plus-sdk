"""Shared bearer-refresh helper for the CLI."""

import logging

from smartbroker_plus_sdk import CachedToken, FileTokenCache
from smartbroker_plus_sdk._cli._client_factory import make_cached_client
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._credential import CredentialEntry

_logger = logging.getLogger(__name__)


def refresh_bearer(
    cli_ctx: CliContext,
    entry: CredentialEntry,
    cached: CachedToken,
    cache: FileTokenCache,
    *,
    client_secret: str,
) -> CachedToken:
    """Refresh an expired bearer and persist the renewed token.

    Performs the OAuth refresh-token exchange for ``entry`` at the
    authorization server stored for it, writes the renewed token back under
    the entry's cache key, and returns it. The token is saved with the
    secret the server just accepted, and only once it has: a rejected
    exchange leaves the cached row as it was.

    Args:
        cli_ctx: The CLI context, carrying the timeout.
        entry: The credential whose bearer is being refreshed.
        cached: The cache entry holding the expired bearer.
        cache: The token cache the refreshed entry is persisted into.
        client_secret: The secret to refresh with: the bound one, or the
            new one ``--rotate-client-secret`` binds.

    Returns:
        The refreshed ``CachedToken``, already persisted under the entry's
        cache key.

    Raises:
        SessionInvalidError: When the OAuth server rejects the
            refresh token with ``invalid_grant``.
        CliConfigurationError: When no authorization server or no client
            secret is known for ``entry``.
    """
    client = make_cached_client(
        entry,
        cached,
        client_secret=client_secret,
        timeout=cli_ctx.timeout,
    )
    token_response = client.refresh_access_token()

    refreshed = CachedToken.from_token_response(
        token_response, client_secret=client_secret
    )
    cache.save(entry.cache_key, refreshed)
    _logger.debug("refreshed bearer for %s", entry.cache_key)
    return refreshed
