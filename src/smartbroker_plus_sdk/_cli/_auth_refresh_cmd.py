"""Auth CLI subcommand — explicit bearer-token refresh."""

from typing import NoReturn

import typer

from smartbroker_plus_sdk._cli._alias_target import chosen_target
from smartbroker_plus_sdk._cli._checked_target import check_target
from smartbroker_plus_sdk._cli._commit_report import report_commit
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._credential import (
    CredentialEntry,
    derive_alias_from_base_url,
    display_long,
    login_command,
)
from smartbroker_plus_sdk._cli._credential_cache import open_credential_cache
from smartbroker_plus_sdk._cli._credential_gate import reject_login_globals
from smartbroker_plus_sdk._cli._credential_session_ended_error import (
    CredentialSessionEndedError,
)
from smartbroker_plus_sdk._cli._error_handler import cli_error_handler
from smartbroker_plus_sdk._cli._output import print_error
from smartbroker_plus_sdk._cli._prepared_credential import prepare_credential
from smartbroker_plus_sdk._cli._refresh_bearer import refresh_bearer
from smartbroker_plus_sdk._cli._secret_policy import CachedPolicy, SecretPolicy
from smartbroker_plus_sdk._exceptions import SessionInvalidError

_NO_ACTIVE = "No active credential. Run 'sbplus auth login' first."
_WITHOUT_THE_NEW_SECRET = (
    " with neither --client-secret nor SMARTBROKER_CLIENT_SECRET set"
)


def _recovery_for(entry: CredentialEntry, *, rotating: bool) -> str:
    """Name the commands that start a new session for ``entry`` alone.

    A rejected rotation leaves the old secret bound, so a logout given the
    new one would be refused; only the login that follows may carry it.
    """
    alias = entry.alias or derive_alias_from_base_url(entry.base_url)
    logout = f"Run 'sbplus auth logout {alias}'"
    if rotating:
        logout = f"{logout}{_WITHOUT_THE_NEW_SECRET}"
    login = login_command(entry, with_new_secret=rotating)
    return (
        f"The session for {display_long(entry)} has ended."
        f" {logout}, then {login} to start a new one."
    )


def _no_cached_token(entry: CredentialEntry) -> NoReturn:
    print_error(f"No cached credentials for {display_long(entry)}")
    raise typer.Exit(1)


def _reject_legacy_account_flag(account: str | None) -> None:
    """Reject the removed ``--account`` flag with a Typer usage error (exit 2)."""
    if account is None:
        return
    print_error(
        "--account is no longer accepted; pass the credential alias "
        "as a positional: 'sbplus auth refresh <alias>'"
    )
    raise typer.Exit(2)


@cli_error_handler
def refresh(
    ctx: typer.Context,
    alias: str | None = typer.Argument(  # noqa: WPS404
        None,
        metavar="[<alias>]",
        help=(
            "Credential alias to refresh (as shown by 'sbplus auth list'). "
            "Defaults to the active credential."
        ),
    ),
    account: str | None = typer.Option(  # noqa: WPS404
        None,
        "--account",
        hidden=True,
        expose_value=True,
    ),
    rotate_client_secret: bool = typer.Option(
        False,
        "--rotate-client-secret",
        help=(
            "Refresh with the secret given with --client-secret or"
            " SMARTBROKER_CLIENT_SECRET and bind it to the credential once its"
            " authorization server accepts it. Without this flag a given"
            " secret must be the bound one."
        ),
    ),
) -> None:
    """Refresh the bearer token of the active or a specified credential."""
    _reject_legacy_account_flag(account)

    cli_ctx: CliContext = ctx.obj
    reject_login_globals(cli_ctx)
    credentials = open_credential_cache(cli_ctx)
    view = credentials.read()
    read = chosen_target(view, alias, "refresh", none_active=_NO_ACTIVE)
    entry = read.entry
    if read.snapshot.token is None:
        _no_cached_token(entry)

    target = check_target(cli_ctx, read)
    policy: CachedPolicy = (
        SecretPolicy.ROTATE if rotate_client_secret else SecretPolicy.REUSE_BOUND
    )
    prepared = prepare_credential(cli_ctx, target, policy) or _no_cached_token(entry)
    # A differing secret is reported before a missing server, and both
    # before the cache migrates.
    target.require_issuer()
    stores = credentials.migrate(view, [prepared])
    try:
        outcome = refresh_bearer(cli_ctx, prepared, stores.tokens)
    except SessionInvalidError as exc:
        raise CredentialSessionEndedError(
            exc, _recovery_for(entry, rotating=rotate_client_secret)
        ) from exc
    report_commit(
        entry,
        outcome,
        success=f"Refreshed {display_long(entry)}",
        new_secret=rotate_client_secret,
    )
