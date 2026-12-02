"""Auth CLI subcommands — login, logout, status, use, list."""

import dataclasses
import logging
import time
from functools import partial
from typing import Callable

import typer
from rich.console import Console
from rich.table import Table

from smartbroker_plus_sdk import (
    ActiveCredential,
    CachedToken,
    FileTokenCache,
    UnparsableRow,
)
from smartbroker_plus_sdk._auth._credential_prefs import CredentialPreferences
from smartbroker_plus_sdk._auth._token_cache._replace_outcome import (
    ReplaceOutcome,
)
from smartbroker_plus_sdk._cli._alias_target import (
    chosen_target,
    named_in,
    named_target,
    reject_raw_key,
)
from smartbroker_plus_sdk._cli._cache_view import CacheView
from smartbroker_plus_sdk._cli._checked_target import (
    CheckedTarget,
    check_target,
    check_targets,
)
from smartbroker_plus_sdk._cli._commit_report import report_commit
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli import _client_factory as factory_mod
from smartbroker_plus_sdk._cli import _credential as credential_mod
from smartbroker_plus_sdk._cli import _prompts as prompts_mod
from smartbroker_plus_sdk._cli._credential import (
    Credential,
    CredentialEntry,
    display_label,
    display_long,
    display_redacted,
    key_for,
)
from smartbroker_plus_sdk._cli._credential_cache import open_credential_cache
from smartbroker_plus_sdk._cli._credential_gate import (
    reject_login_globals,
    require_any_credential,
)
from smartbroker_plus_sdk._cli._credential_read import CredentialRead
from smartbroker_plus_sdk._cli._credential_stores import CredentialStores
from smartbroker_plus_sdk._cli._environments import (
    Environment,
    resolve_environment,
    resolve_custom_environment,
)
from smartbroker_plus_sdk._cli._error_handler import cli_error_handler
from smartbroker_plus_sdk._cli._factory import make_group
from smartbroker_plus_sdk._cli._login_destination import (
    fallback_destination,
    new_credential_destination,
)
from smartbroker_plus_sdk._cli._output import (
    exit_with_error,
    print_error,
    print_success,
)
from smartbroker_plus_sdk._cli._pkce_login import run_pkce
from smartbroker_plus_sdk._cli._prepared_credential import (
    PreparedCredential,
    prepare_credential,
)
from smartbroker_plus_sdk._cli._refresh_bearer import refresh_bearer
from smartbroker_plus_sdk._cli._secret_policy import LoginFallbackPolicy, SecretPolicy
from smartbroker_plus_sdk._cli._session_end import describe_session_end

auth_app = make_group(help="Authentication commands.")

_console = Console()
_err = Console(stderr=True)
_logger = logging.getLogger(__name__)


def _validate_environment(env_str: str) -> None:
    """Raise typer.BadParameter if env_str is not a valid Environment value."""
    try:
        Environment(env_str)
    except ValueError:
        valid = ", ".join(env_item.value for env_item in Environment)
        raise typer.BadParameter(
            f"'{env_str}' is not a valid environment. Choose from: {valid}",
            param_hint="'--env'",
        )


def _pick_existing_or_new(
    cli_ctx: CliContext, view: CacheView, stores: CredentialStores, *, manual: bool
) -> bool:
    """Show the picker if any cached credentials exist.

    Only cached credentials with a preferences row are offered.

    Returns True if an existing credential was activated (caller should return),
    False if the user chose "Add new" or no cached credentials exist.
    """
    if not view.cached_keys:
        return False
    offered = {read.entry.cache_key: read for read in view.offered()}
    choice = prompts_mod.select_credential([read.entry for read in offered.values()])
    if choice == "new":
        return False
    picked = offered[choice.cache_key]
    _activate_or_pkce(cli_ctx, picked, stores, targeted=False, manual=manual)
    return True


def _is_requested(cli_ctx: CliContext, existing: CredentialRead) -> bool:
    """Whether the login names the environment's credential rather than a new one."""
    client_id = existing.entry.client_id
    return (cli_ctx.client_id or client_id) == client_id


def _replace(
    environment: str, existing: CredentialRead, stores: CredentialStores
) -> None:
    """Remove the environment's credential once the user confirms; else exit 1."""
    entry = existing.entry
    confirmed = typer.confirm(
        f"{environment.capitalize()} credential already exists"
        f" — {display_long(entry)}. Replace credentials?",
        default=False,
    )
    if not confirmed:
        exit_with_error("Aborted.")
    stores.tokens.delete(entry.cache_key)
    stores.prefs.delete(entry.cache_key)


def _confirm_credentials_persistence(cli_ctx: CliContext) -> None:
    from smartbroker_plus_sdk import resolve_cache_dir

    cache_dir = resolve_cache_dir(flag_value=cli_ctx.cache_dir)
    tokens_path = str(cache_dir / "tokens.json")
    confirmed = typer.confirm(
        f"Credentials will be stored at {tokens_path}. Continue?",
        default=True,
    )
    if not confirmed:
        raise typer.Exit(1)


def _prefs_for(
    cli_ctx: CliContext, is_custom: bool, alias: str
) -> CredentialPreferences:
    return CredentialPreferences(
        schema_version=1,
        environment=None if is_custom else cli_ctx.environment,
        auth_base_override=cli_ctx.auth_base_override if is_custom else None,
        alias=alias,
    )


def _or_exit(store_call: Callable[[], None]) -> None:
    """Run a prefs-store call; exit 1 with the store's message if it refuses."""
    try:
        store_call()
    except ValueError as exc:
        print_error(str(exc))
        raise typer.Exit(1) from exc


_ALIAS_RETRY_LIMIT = 3


def _default_alias(cli_ctx: CliContext, is_custom: bool) -> str:
    """Suggest the default alias for the alias prompt.

    Named-env mode (sand/prod) returns the canonical reserved name; custom
    mode derives from the auth-base hostname.
    """
    if not is_custom and cli_ctx.environment:
        return cli_ctx.environment
    return credential_mod.derive_alias_from_base_url(cli_ctx.auth_base_override)


_RESERVED_ALIASES = frozenset(
    member.value for member in credential_mod.ReservedCredential
)


def _alias_refusal(
    alias: str,
    cli_ctx: CliContext,
    is_custom: bool,
    aliases_taken: list[str | None],
) -> tuple[str, bool] | None:
    """Why this login refuses ``alias``, and whether a retyped name may follow.

    The one acceptance rule for every candidate — stored, derived or
    typed — checked in order: a reserved name on a custom login, then the
    alias format, which a named-env login's canonical sand/prod name is
    exempt from, then uniqueness against ``aliases_taken``. Only a format
    error invites a retry.

    Returns:
        ``None`` when the alias is accepted, else the message and whether
        the prompt may ask again.
    """
    if is_custom and alias in _RESERVED_ALIASES:
        return (
            f"'{alias}' is a reserved alias for the canonical {alias} environment",
            False,
        )
    if is_custom or alias != cli_ctx.environment:
        try:
            credential_mod.validate_alias(alias)
        except ValueError as exc:
            return str(exc), True
    if credential_mod.is_alias_used(alias, aliases_taken):
        return (
            f"alias '{alias}' is already used by another credential"
            " — see 'sbplus auth list'",
            False,
        )
    return None


def _suggested_alias(
    cli_ctx: CliContext,
    current: str | None,
    is_custom: bool,
    aliases_taken: list[str | None],
) -> str | None:
    """The credential's ``current`` alias on a re-login, else a free derived one.

    Neither is guaranteed to pass: the legacy migration derives names
    without the length limit, the prefs file takes any string, and a
    hostname such as an IPv6 literal is no valid alias at all. Each
    candidate is offered only when ``_alias_refusal`` accepts it, and
    ``None`` — no default, so the user must type one — when neither is.
    The prompt thus never proposes a default it then refuses.
    """
    derived = credential_mod.next_free_alias(
        _default_alias(cli_ctx, is_custom),
        aliases_taken,
        max_length=credential_mod.ALIAS_MAX_LENGTH,
    )
    for candidate in (current, derived):
        if candidate and not _alias_refusal(
            candidate, cli_ctx, is_custom, aliases_taken
        ):
            return candidate
    return None


def _prompt_alias(
    cli_ctx: CliContext,
    current: str | None,
    aliases_taken: list[str | None],
    is_custom: bool,
) -> str:
    """Prompt for the credential alias with an environment-aware default.

    Validates against ``validate_alias``; up to ``_ALIAS_RETRY_LIMIT``
    attempts. Reserved aliases typed on a custom-URL login abort early
    with a reserved-name error. Uniqueness is enforced against
    ``aliases_taken``, every other configured credential's alias. A
    named-env login accepts its canonical sand/prod name, which
    ``validate_alias`` alone would refuse as reserved.

    A re-login is offered its current alias when that alias passes and
    is free. Otherwise the suggestion is the derived name, cut to the
    length limit and stepped aside to the next free variant when taken,
    and no default at all when that too would be refused, so the flow
    never proposes a default it would then reject. Every candidate,
    typed ones included, goes through ``_alias_refusal``.
    """
    default = _suggested_alias(cli_ctx, current, is_custom, aliases_taken)

    for _ in range(_ALIAS_RETRY_LIMIT):
        typed = typer.prompt("Alias", default=default).strip()
        refusal = _alias_refusal(typed, cli_ctx, is_custom, aliases_taken)
        if refusal is None:
            return typed
        message, may_retry = refusal
        if not may_retry:
            exit_with_error(message)
        print_error(message)

    exit_with_error("Too many invalid alias attempts; aborting.")


@auth_app.command()
@cli_error_handler
def login(  # noqa: WPS231
    ctx: typer.Context,
    env: Environment | None = typer.Option(  # noqa: WPS404
        None,
        "--env",
        help="Deployment environment (sand or prod). Overrides the global --env option.",
    ),
    manual: bool = typer.Option(  # noqa: WPS404
        False,
        "--manual",
        help=(
            "Paste the callback URL from the browser's address bar instead of"
            " waiting for it to reach the local listener."
        ),
    ),
) -> None:
    """Log in via OAuth2 PKCE browser flow."""
    cli_ctx: CliContext = ctx.obj
    if env is not None:
        cli_ctx = dataclasses.replace(cli_ctx, environment=env.value)

    credentials = open_credential_cache(cli_ctx)
    view = credentials.read()
    stores = credentials.migrate_unchecked(view)
    is_custom = bool(cli_ctx.auth_base_override)
    env_flag_given = env is not None or bool(cli_ctx.environment)
    id_flag_given = bool(cli_ctx.client_id)

    # ── no-flags path: picker or onboarding ──────────────────────────────
    if not env_flag_given and not id_flag_given and not is_custom:
        if _pick_existing_or_new(cli_ctx, view, stores, manual=manual):
            return

    # ── flagged path: env or id given ────────────────────────────────────
    if cli_ctx.environment:
        _validate_environment(cli_ctx.environment)

    if not is_custom and not cli_ctx.environment:
        chosen_env = typer.prompt("Environment [sand/prod]", default="prod")
        cli_ctx = dataclasses.replace(cli_ctx, environment=chosen_env)
        _validate_environment(cli_ctx.environment)

    if is_custom:
        endpoints = resolve_custom_environment(cli_ctx.auth_base_override)
        base_url = prompts_mod.prompt_if_missing(cli_ctx.base_url or None, "Base URL")
    else:
        endpoints = resolve_environment(Environment(cli_ctx.environment))
        base_url = cli_ctx.base_url or endpoints.api_base_url

    # ── sand/prod auto-redirect or replace-prompt ─────────────────────────
    existing = None
    if not is_custom and cli_ctx.environment:
        existing = view.in_environment(cli_ctx.environment)
    if existing is not None:
        if _is_requested(cli_ctx, existing):
            print_success(
                f"{cli_ctx.environment} already configured — activating instead."
            )
            _activate_or_pkce(cli_ctx, existing, stores, targeted=True, manual=manual)
            return
        _replace(cli_ctx.environment, existing, stores)

    client_id = prompts_mod.prompt_if_missing(cli_ctx.client_id or None, "Client ID")
    credential = Credential(base_url=base_url, client_id=client_id)
    destination = new_credential_destination(cli_ctx, credential, endpoints, view)
    key = key_for(credential)

    if destination.snapshot.token is None:
        _confirm_credentials_persistence(cli_ctx)

    replaced = {key} if existing is None else {key, existing.entry.cache_key}
    aliases_taken = [read.entry.alias for read in view.others(replaced)]
    current = view.read(key).entry.alias
    alias = _prompt_alias(cli_ctx, current, aliases_taken, is_custom)
    prefs = _prefs_for(cli_ctx, is_custom, alias)
    _or_exit(partial(stores.prefs.check_admission, key, prefs))

    outcome = run_pkce(cli_ctx, destination, stores.tokens, manual=manual)

    if outcome is not ReplaceOutcome.ROW_GONE:
        _or_exit(partial(stores.prefs.save, key, prefs))
    entry = CredentialEntry(
        cache_key=key,
        base_url=base_url,
        client_id=client_id,
        alias=alias,
        environment=None if is_custom else cli_ctx.environment,
        auth_base_override=cli_ctx.auth_base_override if is_custom else None,
        is_active=True,
    )
    _finish_login(stores, entry, outcome)


def _finish_login(
    stores: CredentialStores, entry: CredentialEntry, outcome: ReplaceOutcome
) -> None:
    """Activate ``entry`` unless a logout removed it, then report the outcome."""
    if outcome is not ReplaceOutcome.ROW_GONE:
        _set_active(stores, entry)
    report_commit(entry, outcome, success=f"Logged in as {display_long(entry)}")


def _try_refresh(
    cli_ctx: CliContext,
    prepared: PreparedCredential,
    cache: FileTokenCache,
) -> ReplaceOutcome | None:
    """Refresh as ``auth refresh`` does; return None on any failure.

    Login falls back to PKCE rather than surfacing the failure.
    """
    try:
        return refresh_bearer(cli_ctx, prepared, cache)
    except Exception as exc:
        _logger.info("token refresh failed; falling back to PKCE: %s", exc)
        return None


def _activate_or_pkce(
    cli_ctx: CliContext,
    read: CredentialRead,
    stores: CredentialStores,
    *,
    targeted: bool,
    manual: bool,
) -> None:
    """Activate a credential: use cached tokens if valid, refresh if stale, PKCE on failure.

    Args:
        cli_ctx: The CLI context, carrying any supplied client secret.
        read: The credential to activate, with the one read of its token
            row. A valid token activates it as it is; anything that sends a
            request uses it checked.
        stores: The token, active-pointer and preferences stores.
        targeted: Whether the caller named this credential (``--env``) rather
            than picking it from the list: ``LOGIN_TARGETED`` or
            ``LOGIN_PICKED`` chooses the secret.
        manual: Whether ``login --manual`` asked for the paste prompt at once.
    """
    cache = stores.tokens
    entry = read.entry
    token = read.snapshot.token
    if token is not None and not token.is_expired():
        _finish_login(stores, entry, ReplaceOutcome.SAVED)
        return

    target = check_target(cli_ctx, read)
    policy: LoginFallbackPolicy = (
        SecretPolicy.LOGIN_TARGETED if targeted else SecretPolicy.LOGIN_PICKED
    )
    prepared = prepare_credential(cli_ctx, target, policy)
    if prepared is not None and prepared.token.refresh_token:
        refreshed = _try_refresh(cli_ctx, prepared, cache)
        if refreshed is not None:
            _finish_login(stores, entry, refreshed)
            return

    destination = fallback_destination(cli_ctx, target, policy)
    outcome = run_pkce(cli_ctx, destination, cache, manual=manual)
    _finish_login(stores, entry, outcome)


def _set_active(stores: CredentialStores, entry: CredentialEntry) -> None:
    stores.active.save(
        ActiveCredential(base_url=entry.base_url, client_id=entry.client_id)
    )


def _logout_reads(
    view: CacheView, alias: str | None, all_credentials: bool
) -> list[CredentialRead]:
    """The credentials ``auth logout`` acts on, each with its one row read."""
    if all_credentials:
        return view.configured()
    none_active = "No active credential to log out of"
    return [chosen_target(view, alias, "logout", none_active=none_active)]


@auth_app.command()
@cli_error_handler
def logout(  # noqa: WPS213, WPS231
    ctx: typer.Context,
    alias: str | None = typer.Argument(  # noqa: WPS404
        None,
        metavar="[<alias>]",
        help=(
            "Credential alias (as shown by 'sbplus auth list') to log out. "
            "Defaults to the active credential. Mutually exclusive with --all."
        ),
    ),
    all_credentials: bool = typer.Option(  # noqa: WPS404
        False, "--all", help="Log out all cached credentials."
    ),
) -> None:
    """Log out and remove cached tokens."""
    cli_ctx: CliContext = ctx.obj
    reject_login_globals(cli_ctx)

    if alias is not None and all_credentials:
        print_error(
            "positional <alias> and --all are mutually exclusive — "
            "pass an alias for a single credential, or --all to wipe every cache row"
        )
        raise typer.Exit(2)

    credentials = open_credential_cache(cli_ctx)
    view = credentials.read()
    reads = _logout_reads(view, alias, all_credentials)
    revocable, unparsable = _checked_removals(cli_ctx, reads)
    stores = credentials.migrate(view, [*revocable, *unparsable])
    _remove(cli_ctx, revocable, unparsable, stores.tokens)

    if all_credentials:
        for read in reads:
            stores.prefs.delete(read.entry.cache_key)
        stores.active.clear()
        print_success("Logged out of all credentials")
        return

    entry = reads[0].entry
    active = stores.active.load()
    if (
        active
        and active.base_url == entry.base_url
        and active.client_id == entry.client_id
    ):
        stores.active.clear()

    print_success(f"Logged out {display_long(entry)}")


def _print_block_view(target: CheckedTarget, now: float) -> None:
    """Print the canonical block view for ``target``: header + token state lines."""
    _console.print(f"[bold]{display_long(target.entry)}[/bold]")
    token = target.snapshot.token
    if token is None:
        _console.print(
            "[yellow]NOT_LOGGED_IN[/yellow] — token cache missing or corrupt"
        )
        return
    _console.print(f"Status: {_token_status_text(token, now)}")
    _console.print(f"Expires: {_expires_text(token, now)}")
    _console.print(f"Refresh token: {'present' if token.refresh_token else 'absent'}")
    _console.print(
        f"Session ends: {describe_session_end(token.refresh_expires_at, now)}"
    )


@auth_app.command()
@cli_error_handler
def status(  # noqa: WPS213, WPS231
    ctx: typer.Context,
    alias: str | None = typer.Argument(  # noqa: WPS404
        None,
        metavar="[<alias>]",
        help=(
            "Credential alias (as shown by 'sbplus auth list') to inspect. "
            "Defaults to the active credential. Read-only — the active "
            "pointer is not changed."
        ),
    ),
    all_credentials: bool = typer.Option(  # noqa: WPS404
        False, "--all", help="Show all cached credentials."
    ),
) -> None:
    """Show authentication status."""
    cli_ctx: CliContext = ctx.obj
    reject_login_globals(cli_ctx)
    now = time.time()

    if alias is not None and all_credentials:
        print_error(
            "positional <alias> and --all are mutually exclusive — "
            "pass an alias for a single credential, or --all for the table"
        )
        raise typer.Exit(2)

    credentials = open_credential_cache(cli_ctx)
    view = credentials.read()
    if all_credentials:
        credentials.migrate_unchecked(view)
        _print_table(view, now)
        return

    read = view.active() if alias is None else named_target(view, alias, "status")
    target = None if read is None else check_target(cli_ctx, read)
    credentials.migrate(view, [] if target is None else [target])
    if target is None:
        _console.print("[yellow]NOT_LOGGED_IN[/yellow] — run 'sbplus auth login'")
        return
    _print_block_view(target, now)


def _print_table(view: CacheView, now: float) -> None:
    """Print every cached credential's state, as ``auth status --all`` does."""
    reads = view.cached()
    if not reads:
        _console.print("No cached credentials.")
        return
    table = Table(title="Cached Credentials")
    table.add_column("Credential")
    table.add_column("Status")
    table.add_column("Expires")
    table.add_column("Session ends")
    for read in reads:
        entry = read.entry
        token = read.snapshot.token
        if token is None:
            table.add_row(entry.cache_key, "[red]CORRUPT[/red]", "-", "-")
            continue
        label = display_label(entry)
        status_text = _token_status_text(token, now)
        expires_text = _expires_text(token, now)
        session_text = describe_session_end(token.refresh_expires_at, now)
        table.add_row(label, status_text, expires_text, session_text)
    _console.print(table)


@auth_app.command(name="use")
@cli_error_handler
def use_credential(
    ctx: typer.Context,
    alias: str = typer.Argument(  # noqa: WPS404
        help="Credential alias (as shown by 'sbplus auth list') to switch to."
    ),
) -> None:
    """Switch the active credential pointer to the named alias."""
    cli_ctx: CliContext = ctx.obj
    reject_raw_key(alias, "use")

    credentials = open_credential_cache(cli_ctx)
    view = credentials.read()
    require_any_credential(view)
    stores = credentials.migrate_unchecked(view)
    entry = named_in(view, alias).entry

    stores.active.save(
        ActiveCredential(base_url=entry.base_url, client_id=entry.client_id)
    )
    print_success(f"Activated {display_long(entry)}")


@auth_app.command(name="list")
@cli_error_handler
def list_credentials(ctx: typer.Context) -> None:
    """List all cached credentials."""
    cli_ctx: CliContext = ctx.obj
    credentials = open_credential_cache(cli_ctx)
    view = credentials.read()
    credentials.migrate_unchecked(view)
    reads = view.cached()
    if not reads:
        _console.print("No cached credentials.")
        return
    for read in reads:
        prefix = "* " if read.entry.is_active else "  "
        _console.print(f"{prefix}{display_label(read.entry)}")


def _token_status_text(token: CachedToken, now: float) -> str:
    if not token.is_expired(now=now, safety_margin=0):
        return "[green]VALID[/green]"
    if token.refresh_token:
        return "[yellow]EXPIRED (refresh available)[/yellow]"
    return "[red]EXPIRED[/red]"


def _expires_text(token: CachedToken, now: float) -> str:
    remaining = token.expires_at - now
    if remaining > 0:
        return f"{remaining:.0f}s remaining"
    return "expired"


def _checked_removals(
    cli_ctx: CliContext, reads: list[CredentialRead]
) -> tuple[list[PreparedCredential], list[CheckedTarget]]:
    """Check every selector, then every secret, before anything is removed.

    A refusal therefore leaves every credential in place rather than half
    the list removed. Logout binds no secret, so a supplied one must be
    each cached target's own. A credential without a token row has nothing
    to remove and is left out.

    Returns:
        The rows that parsed, prepared for their revocation, and the rows
        that did not, for which no secret is chosen, a supplied one
        included.
    """
    targets = [
        target for target in check_targets(cli_ctx, reads) if target.snapshot.has_row
    ]
    unparsable = [
        target for target in targets if target.snapshot.row is UnparsableRow.ROW
    ]
    prepared = [
        prepare_credential(
            cli_ctx, target, SecretPolicy.REUSE_BOUND, offer_rotation=False
        )
        for target in targets
        if target.snapshot.row is not UnparsableRow.ROW
    ]
    return [value for value in prepared if value is not None], unparsable


def _remove(
    cli_ctx: CliContext,
    revocable: list[PreparedCredential],
    unparsable: list[CheckedTarget],
    tokens: FileTokenCache,
) -> None:
    """Revoke each prepared credential at its own server, then remove each row.

    A row that did not parse has nothing to revoke with; it is removed all
    the same, with a note on stderr.
    """
    for prepared in revocable:
        _revoke(cli_ctx, prepared)
        tokens.delete(prepared.target.entry.cache_key)
    for target in unparsable:
        _note_unreadable_removed(target.entry)
        tokens.delete(target.entry.cache_key)


def _note_unreadable_removed(entry: CredentialEntry) -> None:
    _err.print(
        "Warning: removed the unreadable cached login for "
        f"{display_redacted(entry)}; its server session could not be ended.",
        markup=False,
    )


def _revoke(cli_ctx: CliContext, prepared: PreparedCredential) -> None:
    """End the server session behind ``prepared``; warn on stderr if that fails.

    Builds a bare client rather than going through ``make_client``: logout
    needs no valid bearer, and the near-end notice that ``make_client``
    prints would tell the user to log out while they are doing so. Any
    failure is reported and swallowed, because the caller removes the
    credential locally regardless. That includes the configuration errors
    ``make_cached_client`` raises when no client secret or no authorization
    server is known for it: there is nothing to revoke with, so they become
    the warning by design.
    """
    try:
        factory_mod.make_cached_client(prepared, timeout=cli_ctx.timeout).logout()
    except Exception as exc:
        _err.print(
            f"Warning: could not end the server session for "
            f"{display_long(prepared.target.entry)}: {str(exc).rstrip('.')}."
            " The local credential is removed anyway.",
            markup=False,
        )
