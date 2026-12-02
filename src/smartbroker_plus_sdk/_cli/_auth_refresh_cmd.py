"""Auth CLI subcommand — explicit bearer-token refresh."""

from dataclasses import dataclass

import typer

from smartbroker_plus_sdk import CachedToken, FileTokenCache
from smartbroker_plus_sdk._auth._credential_prefs import (
    CredentialPreferencesStore,
)
from smartbroker_plus_sdk._cli._checked_target import CheckedTarget, check_target
from smartbroker_plus_sdk._cli._client_factory import bound_secret
from smartbroker_plus_sdk._cli._commit_report import report_commit
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._credential import (
    AliasResolutionError,
    Credential,
    CredentialEntry,
    derive_alias_from_base_url,
    display_long,
    entry_for,
    key_for,
    login_command,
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
from smartbroker_plus_sdk._cli._exceptions import CliConfigurationError
from smartbroker_plus_sdk._cli._output import print_error
from smartbroker_plus_sdk._cli._refresh_bearer import refresh_bearer
from smartbroker_plus_sdk._cli._token_commit import TokenCommit
from smartbroker_plus_sdk._exceptions import SessionInvalidError

_ROTATION_NEEDS_A_SECRET = (
    "--rotate-client-secret binds the secret given with --client-secret or"
    " SMARTBROKER_CLIENT_SECRET, and none was given."
)
_WITHOUT_THE_NEW_SECRET = (
    " with neither --client-secret nor SMARTBROKER_CLIENT_SECRET set"
)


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


def _reject_legacy_account_flag(account: str | None) -> None:
    """Reject the removed ``--account`` flag with a Typer usage error (exit 2)."""
    if account is None:
        return
    print_error(
        "--account is no longer accepted; pass the credential alias "
        "as a positional: 'sbplus auth refresh <alias>'"
    )
    raise typer.Exit(2)


def _refresh_secret(
    cli_ctx: CliContext,
    target: CheckedTarget,
    cached: CachedToken,
    *,
    rotate: bool,
) -> str:
    """The secret to refresh with: a new one only when the flag binds it."""
    if not rotate:
        return bound_secret(
            target, supplied=cli_ctx.client_secret, cached=cached.client_secret
        )
    if not cli_ctx.client_secret:
        raise CliConfigurationError(_ROTATION_NEEDS_A_SECRET)
    return cli_ctx.client_secret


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
    cache: FileTokenCache = build_file_cache(cli_ctx)

    entry = _resolve_refresh_target(cli_ctx, alias)

    cached = cache.load(entry.cache_key)
    if cached is None:
        print_error(f"No cached credentials for {display_long(entry)}")
        raise typer.Exit(1)

    target = check_target(cli_ctx, entry)
    secret = _refresh_secret(cli_ctx, target, cached, rotate=rotate_client_secret)
    try:
        outcome = refresh_bearer(
            cli_ctx,
            target,
            cached,
            cache,
            client_secret=secret,
            commit=TokenCommit(started_from=cached, binds_secret=rotate_client_secret),
        )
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
