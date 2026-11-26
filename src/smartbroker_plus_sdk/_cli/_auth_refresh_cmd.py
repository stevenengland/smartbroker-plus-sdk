"""Auth CLI subcommand — explicit bearer-token refresh."""

from dataclasses import dataclass

import typer

from smartbroker_plus_sdk import FileTokenCache
from smartbroker_plus_sdk._auth._credential_prefs import (
    CredentialPreferencesStore,
)
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._credential import (
    AliasResolutionError,
    Credential,
    CredentialEntry,
    derive_alias_from_base_url,
    display_long,
    entry_for,
    key_for,
    resolve_alias,
)
from smartbroker_plus_sdk._cli._credential_gate import reject_login_globals
from smartbroker_plus_sdk._cli._credential_session_ended_error import (
    CredentialSessionEndedError,
)
from smartbroker_plus_sdk._cli._credential_resolver import (
    build_active_store,
    build_file_cache,
    build_prefs_store,
)
from smartbroker_plus_sdk._cli._error_handler import cli_error_handler
from smartbroker_plus_sdk._cli._output import print_error, print_success
from smartbroker_plus_sdk._cli._refresh_bearer import refresh_bearer
from smartbroker_plus_sdk._exceptions import SessionInvalidError


@dataclass(frozen=True)
class _PrefsCarrier:
    """Minimal ``_StoresLike`` adapter for ``resolve_alias``."""

    prefs: CredentialPreferencesStore


def _entry_for_active(cli_ctx: CliContext) -> CredentialEntry:
    """Return a ``CredentialEntry`` for the active credential.

    Raises ``typer.Exit(1)`` with a login pointer if no active credential is
    set. When the prefs row is missing or carries ``alias=None`` (legacy
    pre-migration), the alias is derived from the canonical base URL so
    ``display_long`` always produces a stable user-visible line.
    """
    active = build_active_store(cli_ctx).load()
    if active is None:
        print_error("No active credential. Run 'sbplus auth login' first.")
        raise typer.Exit(1)
    cache_key = key_for(
        Credential(base_url=active.base_url, client_id=active.client_id)
    )
    prefs = build_prefs_store(cli_ctx).load_all().get(cache_key)
    return entry_for(cache_key, prefs, cache_key)


def _resolve_refresh_target(
    cli_ctx: CliContext,
    alias: str | None,
) -> CredentialEntry:
    """Resolve which credential ``auth refresh`` operates on.

    Without a positional ``alias`` the active credential is used. With one,
    the shared :func:`resolve_alias` performs the reserved-first /
    prefs-scan lookup. The raw-cache-key format check runs before any
    store lookup — see AC3 (#402).
    """
    if alias is None:
        return _entry_for_active(cli_ctx)

    if "|" in alias:
        print_error(
            f"'{alias}' looks like a raw cache key; "
            "auth refresh accepts a credential alias — see 'sbplus auth list'"
        )
        raise typer.Exit(1)

    stores = _PrefsCarrier(prefs=build_prefs_store(cli_ctx))
    active = build_active_store(cli_ctx).load()
    active_key = (
        None
        if active is None
        else key_for(Credential(base_url=active.base_url, client_id=active.client_id))
    )
    try:
        return resolve_alias(alias, stores, active_key)
    except AliasResolutionError as exc:
        print_error(str(exc))
        raise typer.Exit(1)


def _login_command(entry: CredentialEntry) -> str:
    """Return the login that recreates ``entry`` at its own authorization server."""
    if entry.environment:
        return f"sbplus auth login --env {entry.environment}"
    if entry.auth_base_override:
        return f"sbplus --auth-base-url {entry.auth_base_override} auth login"
    return "sbplus auth login"


def _recovery_for(entry: CredentialEntry) -> str:
    """Name the commands that start a new session for ``entry`` alone."""
    alias = entry.alias or derive_alias_from_base_url(entry.base_url)
    return (
        f"The session for {display_long(entry)} has ended."
        f" Run 'sbplus auth logout {alias}', then '{_login_command(entry)}'"
        " to start a new one."
    )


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
) -> None:
    """Refresh the bearer token of the active or a specified credential."""
    _reject_legacy_account_flag(account)

    cli_ctx: CliContext = ctx.obj
    reject_login_globals(cli_ctx)
    cache: FileTokenCache = build_file_cache(cli_ctx)

    entry = _resolve_refresh_target(cli_ctx, alias)

    cached = cache.load(entry.cache_key)
    if cached is None:
        print_error(f"No cached credentials for {display_long(entry)}")
        raise typer.Exit(1)

    try:
        refresh_bearer(cli_ctx, entry, cached, cache)
    except SessionInvalidError as exc:
        raise CredentialSessionEndedError(exc, _recovery_for(entry)) from exc
    print_success(f"Refreshed {display_long(entry)}")
