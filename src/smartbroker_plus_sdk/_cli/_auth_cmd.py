"""Auth CLI subcommands — login, logout, status, use, list."""

import dataclasses
import time

import typer
from rich.console import Console
from rich.table import Table

from smartbroker_plus_sdk import (
    ActiveCredential,
    CachedToken,
    UnparsableRow,
)
from smartbroker_plus_sdk._auth._credential_prefs import CredentialPreferences
from smartbroker_plus_sdk._auth._token_cache._replace_outcome import (
    ReplaceOutcome,
)
from smartbroker_plus_sdk._cli._cache_view import CacheView
from smartbroker_plus_sdk._cli._checked_target import CheckedTarget
from smartbroker_plus_sdk._cli._commit_report import report_commit
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli import _alias_target as alias_target_mod
from smartbroker_plus_sdk._cli import _checked_target as checked_target_mod
from smartbroker_plus_sdk._cli import _credential as credential_mod
from smartbroker_plus_sdk._cli import _login_destination as destination_mod
from smartbroker_plus_sdk._cli import _prompts as prompts_mod
from smartbroker_plus_sdk._cli._credential import (
    Credential,
    CredentialEntry,
    display_label,
    display_long,
    key_for,
    login_command,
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
from smartbroker_plus_sdk._cli._environment_claim import require_environment_free
from smartbroker_plus_sdk._cli._error_handler import cli_error_handler
from smartbroker_plus_sdk._cli._existing_login import log_in_existing
from smartbroker_plus_sdk._cli._factory import make_group
from smartbroker_plus_sdk._cli._login_completion import finish_new_login
from smartbroker_plus_sdk._cli._logout_removal import clear_pointer_to, remove_checked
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
from smartbroker_plus_sdk._cli._secret_policy import SecretPolicy
from smartbroker_plus_sdk._cli._session_end import describe_session_end

auth_app = make_group(help="Authentication commands.")

_console = Console()
_err = Console(stderr=True)
_LOGIN_REQUIRED = "[yellow]LOGIN REQUIRED[/yellow]"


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
    log_in_existing(cli_ctx, picked, view, stores, targeted=False, manual=manual)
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
            log_in_existing(
                cli_ctx, existing, view, stores, targeted=True, manual=manual
            )
            return
        _replace(cli_ctx.environment, existing, stores)

    client_id = prompts_mod.prompt_if_missing(cli_ctx.client_id or None, "Client ID")
    credential = Credential(base_url=base_url, client_id=client_id)
    prefs_environment = None if is_custom else cli_ctx.environment
    destination = destination_mod.new_credential_destination(
        cli_ctx, credential, endpoints, view, environment=prefs_environment
    )
    key = key_for(credential)

    if destination.snapshot.token is None:
        _confirm_credentials_persistence(cli_ctx)

    # Login reads and migrates once, so the aliases its row may not take come
    # from that one view, less the row a replacement removed.
    replaced = {key} if existing is None else {key, existing.entry.cache_key}
    aliases_taken = [read.entry.alias for read in view.configured(replaced)]
    current = view.read(key).entry.alias
    alias = _prompt_alias(cli_ctx, current, aliases_taken, is_custom)
    prefs = _prefs_for(cli_ctx, is_custom, alias)
    require_environment_free(view, destination.environment, replaced)

    named = destination_mod.named_destination(destination, alias)
    outcome = run_pkce(cli_ctx, named, stores.tokens, manual=manual)
    entry = CredentialEntry(
        cache_key=key,
        base_url=base_url,
        client_id=client_id,
        alias=alias,
        environment=prefs_environment,
        auth_base_override=cli_ctx.auth_base_override if is_custom else None,
        is_active=True,
    )
    finish_new_login(
        stores, view, entry, prefs, outcome, issuer=named.endpoints.auth_url
    )


def _logout_reads(
    view: CacheView, alias: str | None, all_credentials: bool
) -> list[CredentialRead]:
    """The credentials ``auth logout`` acts on, each with its one row read."""
    if all_credentials:
        return view.configured()
    none_active = "No active credential to log out of"
    return [
        alias_target_mod.chosen_target(view, alias, "logout", none_active=none_active)
    ]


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
    kept = remove_checked(
        cli_ctx, revocable, unparsable, stores, keep_description=not all_credentials
    )
    for kept_entry in kept:
        report_commit(kept_entry, ReplaceOutcome.ROW_CHANGED, success="")

    removed = [read.entry for read in reads if read.entry not in kept]
    if all_credentials:
        for removed_entry in removed:
            stores.prefs.delete(removed_entry.cache_key)
        clear_pointer_to(stores, removed, unless_unset=False)
        if kept:
            print_success(
                f"Logged out of every other credential; kept {len(kept)}"
                " that another command updated meanwhile"
            )
        else:
            print_success("Logged out of all credentials")
        return

    if kept:
        return
    entry = reads[0].entry
    clear_pointer_to(stores, [entry], unless_unset=True)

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
    if target.binds_issuer:
        _console.print(f"Status: {_token_status_text(token, now)}")
    else:
        _console.print(f"Status: {_LOGIN_REQUIRED}")
        _console.print(
            "This cached login records no authorization server, so it is not"
            f" used. Log in to it again with {login_command(target.entry)}.",
            markup=False,
        )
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

    read = (
        view.active()
        if alias is None
        else alias_target_mod.named_target(view, alias, "status")
    )
    target = None if read is None else checked_target_mod.check_target(cli_ctx, read)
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
        status_text = _token_status_text(token, now) if read.bound else _LOGIN_REQUIRED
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
    alias_target_mod.reject_raw_key(alias, "use")

    credentials = open_credential_cache(cli_ctx)
    view = credentials.read()
    require_any_credential(view)
    # Migrating before the alias lookup keeps the order this command had
    # before the credential cache existed. The cache does not require it.
    stores = credentials.migrate_unchecked(view)
    entry = alias_target_mod.named_in(view, alias).entry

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
        target
        for target in checked_target_mod.check_targets(cli_ctx, reads)
        if target.snapshot.has_row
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
    return [credential for credential in prepared if credential is not None], unparsable
