"""How an auth command reports a token it may not have been able to save."""

import typer

from smartbroker_plus_sdk._auth._token_cache._replace_outcome import (
    ReplaceOutcome,
)
from smartbroker_plus_sdk._cli._credential import (
    CredentialEntry,
    display_long,
    login_command,
)
from smartbroker_plus_sdk._cli._output import print_success
from smartbroker_plus_sdk._exceptions import AuthenticationError


def report_commit(
    entry: CredentialEntry,
    outcome: ReplaceOutcome,
    *,
    success: str,
    new_secret: bool = False,
) -> None:
    """Tell the operator what became of the token the command obtained.

    A row another command replaced meanwhile holds a newer, working
    credential, so the command still succeeds but says that it kept those
    tokens rather than claiming its own were saved. A row a logout removed
    meanwhile leaves nothing cached, so the command fails.

    Args:
        entry: The credential the command refreshed or logged in.
        outcome: What the cache did with the command's token.
        success: The message announcing a saved token.
        new_secret: Whether the command was binding a new client secret,
            which a removed row means was not saved either.

    Raises:
        AuthenticationError: When the row was removed meanwhile.
    """
    label = display_long(entry)
    if outcome is ReplaceOutcome.SAVED:
        print_success(success)
    elif outcome is ReplaceOutcome.ROW_CHANGED:
        typer.echo(
            f"Another command updated {label} meanwhile; its tokens were kept.",
            err=True,
        )
    else:
        lost = "the new secret was not saved" if new_secret else "nothing was saved"
        login = login_command(entry, with_new_secret=new_secret)
        raise AuthenticationError(
            f"{label} was logged out meanwhile, so {lost}."
            f" Run {login} to log in again."
        )
