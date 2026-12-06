"""The browser login: the OAuth authorization-code grant with PKCE.

This is the only CLI code that builds a token row from a token response.
"""

from smartbroker_plus_sdk import CachedToken, FileTokenCache, IssuerBinding
from smartbroker_plus_sdk._auth._token_cache._replace_outcome import (
    ReplaceOutcome,
)
from smartbroker_plus_sdk._cli import _client_factory as factory_mod
from smartbroker_plus_sdk._cli._browser_exchange import exchange_in_browser
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._environment_claim import require_still_free
from smartbroker_plus_sdk._cli._login_destination import LoginDestination
from smartbroker_plus_sdk._cli._token_commit import login_commit

_ANNOUNCEMENT = "[dim]Opening browser for authentication...[/dim]"


def run_pkce(
    cli_ctx: CliContext,
    destination: LoginDestination,
    cache: FileTokenCache,
    *,
    manual: bool,
) -> ReplaceOutcome:
    """Execute the PKCE authorization code flow and persist the resulting token.

    The token row is the login's commit: one replacement writes the new
    pair, the secret, the authorization server that issued the pair, and
    the environment and alias the login chose, so whatever fails after it,
    the row never pairs the new tokens with another login's server. It is
    written over the row ``destination`` read, as the commit derived from it
    allows (see ``TokenCommit``). A row that claims a named environment is
    written only once the one-credential-per-environment rule, judged again
    on the cache as it is then, still admits it.

    Args:
        cli_ctx: The CLI context, carrying the timeout and redirect URI.
        destination: The credential being logged in, its authorization
            server, the secret to exchange with and save, and the
            environment and alias to save with them.
        cache: The token cache the new token is persisted into.
        manual: Whether ``login --manual`` asked for the paste prompt at once.

    Returns:
        Whether the token was saved, and if not, whether the row had
        changed or was gone.
    """
    client = factory_mod.make_login_client(destination, timeout=cli_ctx.timeout)
    token_response = exchange_in_browser(
        cli_ctx,
        client,
        client_id=destination.credential.client_id,
        endpoints=destination.endpoints,
        announcement=_ANNOUNCEMENT,
        manual=manual,
    )

    cached_token = CachedToken.from_token_response(
        token_response,
        client_secret=destination.secret or None,
        binding=IssuerBinding(
            issuer=destination.endpoints.auth_url,
            environment=destination.environment,
            alias=destination.alias,
        ),
    )
    require_still_free(cli_ctx, destination)
    return login_commit(destination).write(cache, cached_token)
