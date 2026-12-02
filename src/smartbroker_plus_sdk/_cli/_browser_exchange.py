"""The browser step of every login: PKCE authorization, then the code exchange.

``auth login`` and the automatic re-login after an ended session both run it.
They differ only in what they pass in, and in what they do with the token it
returns: login commits it to the row its destination read, the re-login hands
it to the client factory, which seeds the session's client with it and writes
it once.
"""

from rich.console import Console

from smartbroker_plus_sdk._auth._oauth import (
    build_authorize_url,
    generate_code_challenge,
    generate_code_verifier,
)
from smartbroker_plus_sdk._cli import _prompts as prompts_mod
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._environments import (
    AuthEndpoints,
    resolve_redirect_uri,
)
from smartbroker_plus_sdk._cli._oauth_browser import wait_for_authorization_code
from smartbroker_plus_sdk._client import SmartbrokerClient
from smartbroker_plus_sdk._models._auth import TokenResponse

_err = Console(stderr=True)


def exchange_in_browser(
    cli_ctx: CliContext,
    client: SmartbrokerClient,
    *,
    client_id: str,
    endpoints: AuthEndpoints,
    announcement: str,
    manual: bool = False,
) -> TokenResponse:
    """Authorize in the browser and exchange the code on ``client``.

    The browser authorizes ``client_id`` at ``endpoints`` and the code is
    exchanged on ``client``, so ``client`` must have been built for that
    client id at that server: a code is only valid where it was issued.
    Both callers build all three from one value, login from its
    destination and the re-login from the session's prepared credential.

    Args:
        cli_ctx: The CLI context, carrying the redirect URI and whether the
            run may prompt.
        client: The client the code is exchanged on, built for ``client_id``
            at ``endpoints``; it holds the new pair afterwards.
        client_id: The OAuth client the browser authorizes.
        endpoints: The authorization server the browser and the exchange use.
        announcement: The line printed to stderr before the browser opens.
        manual: Whether ``login --manual`` asked for the paste prompt at once.

    Returns:
        The token response of the code exchange.
    """
    verifier = generate_code_verifier()
    challenge = generate_code_challenge(verifier)
    state = generate_code_verifier()
    redirect_uri = resolve_redirect_uri(cli_ctx.redirect_uri, endpoints)

    auth_url = build_authorize_url(
        endpoints,
        client_id=client_id,
        redirect_uri=redirect_uri,
        code_challenge=challenge,
        state=state,
    )

    _err.print(announcement)
    code = wait_for_authorization_code(
        redirect_uri=redirect_uri,
        state=state,
        auth_url=auth_url,
        manual=manual,
        interactive=not cli_ctx.non_interactive and prompts_mod.stdin_is_tty(),
    )
    return client.exchange_authorization_code(
        code=code,
        redirect_uri=redirect_uri,
        code_verifier=verifier,
    )
