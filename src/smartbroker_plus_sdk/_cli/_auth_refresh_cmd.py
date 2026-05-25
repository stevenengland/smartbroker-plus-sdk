"""Auth CLI subcommand — explicit bearer-token refresh."""

import typer

from smartbroker_plus_sdk import FileTokenCache
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._credential import Credential, key_for
from smartbroker_plus_sdk._cli._credential_resolver import (
    build_active_store,
    build_file_cache,
)
from smartbroker_plus_sdk._cli._error_handler import cli_error_handler
from smartbroker_plus_sdk._cli._output import print_error, print_success
from smartbroker_plus_sdk._cli._refresh_bearer import refresh_bearer


def _resolve_refresh_target(
    cli_ctx: CliContext,
    account: str | None,
    cache: FileTokenCache,
) -> Credential:
    """Resolve which credential ``auth refresh`` operates on.

    Without ``--account`` the active credential is used. With ``--account``
    the given cache key selects a specific credential; the key is rejected
    if it is absent from the cache.
    """
    if account is None:
        active = build_active_store(cli_ctx).load()
        if active is None:
            print_error("No active credential. Run 'sbplus auth login' first.")
            raise typer.Exit(1)
        return Credential(base_url=active.base_url, client_id=active.client_id)

    if account not in cache.keys():
        print_error(f"Credential '{account}' not found in cache")
        raise typer.Exit(1)
    base_url, client_id = account.split("|", 1)
    return Credential(base_url=base_url, client_id=client_id)


@cli_error_handler
def refresh(
    ctx: typer.Context,
    account: str | None = typer.Option(
        None,
        "--account",
        help=(
            "Credential key (base_url|client_id) to refresh. Defaults to the "
            "active credential. Note: this is the local credential-cache key, "
            "not a trading account number — SMARTBROKER_ACCOUNT is ignored "
            "here."
        ),
    ),
) -> None:
    """Refresh the bearer token of the active or a specified credential."""
    cli_ctx: CliContext = ctx.obj
    cache = build_file_cache(cli_ctx)

    target = _resolve_refresh_target(cli_ctx, account, cache)

    cached = cache.load(key_for(target))
    if cached is None:
        print_error(f"No cached credentials for {target.client_id} @ {target.base_url}")
        raise typer.Exit(1)

    refresh_bearer(cli_ctx, target, cached, cache)
    print_success(f"Refreshed bearer for {target.client_id} @ {target.base_url}")
