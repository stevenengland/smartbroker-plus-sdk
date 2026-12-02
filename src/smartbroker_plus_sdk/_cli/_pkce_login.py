"""The browser login: the OAuth authorization-code grant with PKCE."""

from rich.console import Console

from smartbroker_plus_sdk import CachedToken, FileTokenCache
from smartbroker_plus_sdk._auth._oauth import (
    build_authorize_url,
    generate_code_challenge,
    generate_code_verifier,
)
from smartbroker_plus_sdk._auth._token_cache._replace_outcome import (
    ReplaceOutcome,
)
from smartbroker_plus_sdk._cli import _client_factory as factory_mod
from smartbroker_plus_sdk._cli import _prompts as prompts_mod
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._credential import Credential, key_for
from smartbroker_plus_sdk._cli._environments import (
    AuthEndpoints,
    resolve_redirect_uri,
)
from smartbroker_plus_sdk._cli._oauth_browser import wait_for_authorization_code
from smartbroker_plus_sdk._cli._token_commit import TokenCommit

_err = Console(stderr=True)


def _can_prompt(cli_ctx: CliContext) -> bool:
    """Whether this run may offer the user a prompt at all."""
    return not cli_ctx.non_interactive and prompts_mod.stdin_is_tty()


def run_pkce(
    cli_ctx: CliContext,
    credential: Credential,
    endpoints: AuthEndpoints,
    cache: FileTokenCache,
    *,
    manual: bool,
    commit: TokenCommit,
) -> ReplaceOutcome:
    """Execute the PKCE authorization code flow and persist the resulting token.

    Args:
        cli_ctx: The CLI context, carrying the secret to exchange with.
        credential: The credential being logged in.
        endpoints: Its authorization server.
        cache: The token cache the new token is persisted into.
        manual: Whether ``login --manual`` asked for the paste prompt at once.
        commit: Which row the new token may be written over.

    Returns:
        Whether the token was saved, and if not, whether the row had
        changed or was gone.
    """
    client = factory_mod.make_client_no_auth(
        credential, endpoints, cli_ctx.client_secret, cli_ctx.timeout
    )

    verifier = generate_code_verifier()
    challenge = generate_code_challenge(verifier)
    state = generate_code_verifier()
    redirect_uri = resolve_redirect_uri(cli_ctx.redirect_uri, endpoints)

    auth_url = build_authorize_url(
        endpoints,
        client_id=credential.client_id,
        redirect_uri=redirect_uri,
        code_challenge=challenge,
        state=state,
    )

    _err.print("[dim]Opening browser for authentication...[/dim]")
    code = wait_for_authorization_code(
        redirect_uri=redirect_uri,
        state=state,
        auth_url=auth_url,
        manual=manual,
        interactive=_can_prompt(cli_ctx),
    )

    token_response = client.exchange_authorization_code(
        code=code,
        redirect_uri=redirect_uri,
        code_verifier=verifier,
    )

    cached_token = CachedToken.from_token_response(
        token_response,
        client_secret=cli_ctx.client_secret or None,
    )
    return commit.write(cache, key_for(credential), cached_token)
