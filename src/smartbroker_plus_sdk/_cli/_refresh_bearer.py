"""Shared bearer-refresh helper for 2FA-gated CLI flows."""

import dataclasses
import logging
import time

from smartbroker_plus_sdk import CachedToken, FileTokenCache
from smartbroker_plus_sdk._cli._client_factory import (
    make_client_no_auth,
    rebuild_cached_token,
)
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._credential import Credential, key_for

_logger = logging.getLogger(__name__)


def refresh_bearer(
    cli_ctx: CliContext,
    credential: Credential,
    cached: CachedToken,
    cache: FileTokenCache,
) -> CachedToken:
    """Refresh an expired bearer and persist the renewed token.

    Performs the OAuth refresh-token exchange for ``credential``, writes
    the renewed token back under the credential's cache key, and returns
    it. The nested ``two_factor`` snapshot and the ``client_secret`` are
    carried over verbatim from ``cached``; only the bearer fields are
    replaced with the values from the refresh response.

    Args:
        cli_ctx: The CLI context.
        credential: The credential whose bearer is being refreshed.
        cached: The cache entry holding the expired bearer.
        cache: The token cache the refreshed entry is persisted into.

    Returns:
        The refreshed ``CachedToken``, already persisted under
        ``key_for(credential)``.

    Raises:
        RefreshTokenExpiredError: When the OAuth server rejects the
            refresh token with ``invalid_grant``.
    """
    client_secret = cli_ctx.client_secret or cached.client_secret or ""
    refresh_ctx = dataclasses.replace(cli_ctx, client_secret=client_secret)
    client = make_client_no_auth(refresh_ctx, credential)
    client.set_credentials(
        access_token=cached.access_token,
        refresh_token=cached.refresh_token,
        expires_in=0,
    )
    token_response = client.refresh_access_token()

    refreshed = rebuild_cached_token(
        cached,
        access_token=token_response.access_token,
        refresh_token=token_response.refresh_token or "",
        expires_at=time.time() + token_response.expires_in,
        client_secret=cached.client_secret,
    )
    cache.save(key_for(credential), refreshed)
    _logger.debug("refreshed bearer for %s", key_for(credential))
    return refreshed
