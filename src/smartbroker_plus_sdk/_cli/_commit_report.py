"""How an auth command reports a token it may not have been able to save."""

import typer

from smartbroker_plus_sdk._auth._token_cache._replace_outcome import (
    ReplaceOutcome,
)
from smartbroker_plus_sdk._cli._credential import (
    CredentialEntry,
    display_redacted,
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
    tokens rather than claiming its own were saved; a rotation fails there
    instead, since the secret it was asked to bind was not saved. A row a
    logout removed meanwhile leaves nothing cached, so the command fails.
    Every note names the credential without URL userinfo.

    Args:
        entry: The credential the command refreshed or logged in.
        outcome: What the cache did with the command's token.
        success: The message announcing a saved token.
        new_secret: Whether the command was binding a new client secret,
            which a removed row means was not saved either.

    Raises:
        AuthenticationError: When the row was removed meanwhile.
        typer.Exit: When a rotation found the row replaced meanwhile.
    """
    label = display_redacted(entry)
    if outcome is ReplaceOutcome.SAVED:
        print_success(success)
    elif outcome is ReplaceOutcome.ROW_CHANGED:
        kept = f"Another command updated {label} meanwhile; its tokens were kept"
        if new_secret:
            typer.echo(f"{kept}, so the new secret was not saved.", err=True)
            raise typer.Exit(1)
        typer.echo(f"{kept}.", err=True)
    else:
        raise logged_out_meanwhile(entry, new_secret=new_secret)


def logged_out_meanwhile(
    entry: CredentialEntry, *, new_secret: bool = False
) -> AuthenticationError:
    """The error for a token whose row a logout removed while it was obtained.

    Args:
        entry: The credential the command refreshed or logged in.
        new_secret: Whether the command was binding a new client secret.

    Returns:
        The error naming the credential and the login that recovers it.
    """
    lost = "the new secret was not saved" if new_secret else "nothing was saved"
    login = login_command(entry, with_new_secret=new_secret)
    return AuthenticationError(
        f"{display_redacted(entry)} was logged out meanwhile, so {lost}."
        f" Run {login} to log in again."
    )
