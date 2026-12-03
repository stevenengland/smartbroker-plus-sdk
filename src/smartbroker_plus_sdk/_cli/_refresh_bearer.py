"""Shared bearer-refresh helper for the CLI."""

import logging

from smartbroker_plus_sdk import FileTokenCache
from smartbroker_plus_sdk._auth._token_cache._replace_outcome import (
    ReplaceOutcome,
)
from smartbroker_plus_sdk._cli._client_factory import make_cached_client
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._prepared_credential import PreparedCredential
from smartbroker_plus_sdk._cli._token_commit import refresh_commit

_logger = logging.getLogger(__name__)


def refresh_bearer(
    cli_ctx: CliContext,
    prepared: PreparedCredential,
    cache: FileTokenCache,
) -> ReplaceOutcome:
    """Refresh an expired bearer and persist the renewed token.

    Performs the OAuth refresh-token exchange for the prepared credential at
    the authorization server its token row binds and writes the renewed
    token back under the entry's cache key. The token is saved with the
    prepared secret, the one the server just accepted, and only once it has:
    a rejected exchange leaves the cached row as it was. It is derived from
    the row the refresh started from, so it keeps that row's server,
    environment and alias.

    The commit is derived from ``prepared``: the renewed token is written
    over the row ``prepared`` was read from, and binds its secret only when
    its policy took that secret from the operator (see ``TokenCommit``).

    Args:
        cli_ctx: The CLI context, carrying the timeout.
        prepared: The credential whose bearer is being refreshed, its cached
            token and the secret its policy chose: the bound one, or the new
            one ``--rotate-client-secret`` binds.
        cache: The token cache the refreshed entry is persisted into.

    Returns:
        Whether the refreshed token was saved, and if not, whether the row
        had changed or was gone.

    Raises:
        SessionInvalidError: When the OAuth server rejects the
            refresh token with ``invalid_grant``.
        CliConfigurationError: When the token row binds no authorization
            server, or no client secret is known for the credential.
    """
    client = make_cached_client(prepared, timeout=cli_ctx.timeout)
    token_response = client.refresh_access_token()

    refreshed = prepared.token.renewed(token_response, client_secret=prepared.secret)
    outcome = refresh_commit(prepared).write(cache, refreshed)
    _logger.debug("refreshed bearer for %s", prepared.target.entry.cache_key)
    return outcome
