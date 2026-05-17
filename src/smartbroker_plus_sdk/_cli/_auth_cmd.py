"""Auth CLI subcommands — login, logout, status, use, list."""

import contextlib
import dataclasses
import logging
import time

import typer
from rich.console import Console
from rich.table import Table

from smartbroker_plus_sdk import (
    ActiveAccount,
    ActiveAccountStore,
    CachedToken,
    FileTokenCache,
)
from smartbroker_plus_sdk._auth._account_prefs import (
    AccountPreferences,
    AccountPreferencesStore,
)
from smartbroker_plus_sdk._auth._oauth import (
    build_authorize_url,
    generate_code_challenge,
    generate_code_verifier,
)
from smartbroker_plus_sdk._cli._account_resolver import (
    ResolvedAccount,
    build_active_store,
    build_file_cache,
    build_prefs_store,
    cache_key_for,
    resolve_account,
)
from smartbroker_plus_sdk._cli._account_gate import require_any_account
from smartbroker_plus_sdk._cli._client_factory import make_client, make_client_no_auth
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._environments import (
    AuthEndpoints,
    Environment,
    resolve,
    resolve_custom,
)
from smartbroker_plus_sdk._cli._error_handler import cli_error_handler
from smartbroker_plus_sdk._cli._factory import make_group
from smartbroker_plus_sdk._cli._oauth_browser import wait_for_authorization_code
from smartbroker_plus_sdk._cli._output import print_error, print_success
from smartbroker_plus_sdk._cli._prompts import (
    AccountEntry,
    prompt_if_missing,
    select_account,
)

auth_app = make_group(help="Authentication commands.")

_console = Console()
_err = Console(stderr=True)
_logger = logging.getLogger(__name__)


@dataclasses.dataclass(frozen=True)
class _AuthStores:
    """Bundles the three account-related stores built from a CliContext."""

    cache: FileTokenCache
    active: ActiveAccountStore
    prefs: AccountPreferencesStore


def _make_stores(ctx: CliContext) -> _AuthStores:
    return _AuthStores(
        cache=build_file_cache(ctx),
        active=build_active_store(ctx),
        prefs=build_prefs_store(ctx),
    )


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


def _active_key(stores: _AuthStores) -> str | None:
    active = stores.active.load()
    if not active:
        return None
    return cache_key_for(
        ResolvedAccount(base_url=active.base_url, client_id=active.client_id)
    )


def _entry_for_key(
    key: str,
    stores: _AuthStores,
    active_key: str | None,
) -> AccountEntry | None:
    parts = key.split("|", 1)
    if len(parts) != 2:
        return None
    pref = stores.prefs.load(key)
    if pref is None:
        return None
    return AccountEntry(
        cache_key=key,
        base_url=parts[0],
        client_id=parts[1],
        alias=pref.alias,
        environment=pref.environment,
        auth_base_override=pref.auth_base_override,
        is_active=key == active_key,
    )


def _pick_existing_or_new(cli_ctx: CliContext, stores: _AuthStores) -> bool:
    """Show the picker if any cached accounts exist.

    Returns True if an existing account was activated (caller should return),
    False if the user chose "Add new" or no cached accounts exist.
    """
    keys = stores.cache.keys()
    if not keys:
        return False
    active_key = _active_key(stores)
    entries: list[AccountEntry] = []
    for key in keys:
        entry = _entry_for_key(key, stores, active_key)
        if entry is not None:
            entries.append(entry)
    choice = select_account(entries)
    if choice == "new":
        return False
    _activate_or_pkce(cli_ctx, choice, stores)
    return True


def _maybe_replace_env_account(
    cli_ctx: CliContext, stores: _AuthStores, environment: str
) -> bool:
    """Handle the sand/prod singleton guard.

    Returns True if the existing account was activated (caller should return).
    """
    existing_entry = _find_env_account(stores, environment)
    if existing_entry is None:
        return False
    requested_id = cli_ctx.client_id or existing_entry.client_id
    if requested_id == existing_entry.client_id:
        print_success(f"{environment} already configured — activating instead.")
        _activate_or_pkce(cli_ctx, existing_entry, stores)
        return True
    confirmed = typer.confirm(
        f"{environment.capitalize()} account already exists"
        f" (client_id: {existing_entry.client_id}). Replace credentials?",
        default=False,
    )
    if not confirmed:
        print_error("Aborted.")
        raise typer.Exit(1)
    stores.cache.delete(existing_entry.cache_key)
    stores.prefs.delete(existing_entry.cache_key)
    return False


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


def _save_prefs(
    stores: _AuthStores,
    cli_ctx: CliContext,
    account: ResolvedAccount,
    is_custom: bool,
    alias: str | None,
) -> None:
    if is_custom:
        prefs = AccountPreferences(
            schema_version=1,
            environment=None,
            auth_base_override=cli_ctx.auth_base_override,
            alias=alias,
        )
    else:
        prefs = AccountPreferences(
            schema_version=1,
            environment=cli_ctx.environment,
            auth_base_override=None,
        )
    try:
        stores.prefs.save(cache_key_for(account), prefs)
    except ValueError as exc:
        print_error(str(exc))
        raise typer.Exit(1) from exc


@auth_app.command()
@cli_error_handler
def login(  # noqa: WPS231
    ctx: typer.Context,
    env: Environment | None = typer.Option(  # noqa: WPS404
        None,
        "--env",
        help="Deployment environment (sand or prod). Overrides the global --env option.",
    ),
) -> None:
    """Log in via OAuth2 PKCE browser flow."""
    cli_ctx: CliContext = ctx.obj
    if env is not None:
        cli_ctx = dataclasses.replace(cli_ctx, environment=env.value)

    stores = _make_stores(cli_ctx)
    is_custom = bool(cli_ctx.auth_base_override)
    env_flag_given = env is not None or bool(cli_ctx.environment)
    id_flag_given = bool(cli_ctx.client_id)

    # ── no-flags path: picker or onboarding ──────────────────────────────
    if not env_flag_given and not id_flag_given and not is_custom:
        if _pick_existing_or_new(cli_ctx, stores):
            return

    # ── flagged path: env or id given ────────────────────────────────────
    if cli_ctx.environment:
        _validate_environment(cli_ctx.environment)

    if not is_custom and not cli_ctx.environment:
        chosen_env = typer.prompt("Environment [sand/prod]", default="prod")
        cli_ctx = dataclasses.replace(cli_ctx, environment=chosen_env)
        _validate_environment(cli_ctx.environment)

    if is_custom:
        endpoints = resolve_custom(cli_ctx.auth_base_override)
        base_url = prompt_if_missing(cli_ctx.base_url or None, "Base URL")
    else:
        endpoints = resolve(Environment(cli_ctx.environment))
        base_url = cli_ctx.base_url or endpoints.api_base_url

    # ── sand/prod auto-redirect or replace-prompt ─────────────────────────
    if not is_custom and cli_ctx.environment:
        if _maybe_replace_env_account(cli_ctx, stores, cli_ctx.environment):
            return

    client_id = prompt_if_missing(cli_ctx.client_id or None, "Client ID")
    client_secret = prompt_if_missing(
        cli_ctx.client_secret or None, "Client secret", secret=True
    )
    account = ResolvedAccount(base_url=base_url, client_id=client_id)

    if stores.cache.load(cache_key_for(account)) is None:
        _confirm_credentials_persistence(cli_ctx)

    resolved_ctx = dataclasses.replace(cli_ctx, client_secret=client_secret)
    _run_pkce(resolved_ctx, account, endpoints, stores.cache)

    if is_custom:
        alias_raw = typer.prompt("Label (optional, Enter to skip)", default="")
        alias: str | None = alias_raw.strip() or None
    else:
        alias = None

    _save_prefs(stores, cli_ctx, account, is_custom, alias)
    stores.active.save(ActiveAccount(base_url=base_url, client_id=client_id))
    print_success(f"Logged in as {client_id} @ {base_url}")


def _run_pkce(
    cli_ctx: CliContext,
    account: ResolvedAccount,
    endpoints: AuthEndpoints,
    cache: FileTokenCache,
) -> None:
    """Execute the PKCE authorization code flow and persist the resulting token."""
    client = make_client_no_auth(cli_ctx, account)

    verifier = generate_code_verifier()
    challenge = generate_code_challenge(verifier)
    state = generate_code_verifier()

    auth_url = build_authorize_url(
        auth_base=endpoints.auth_url,
        client_id=account.client_id,
        redirect_uri=cli_ctx.redirect_uri,
        code_challenge=challenge,
        state=state,
    )

    _err.print("[dim]Opening browser for authentication...[/dim]")
    code = wait_for_authorization_code(
        redirect_uri=cli_ctx.redirect_uri,
        state=state,
        auth_url=auth_url,
    )

    token_response = client.exchange_authorization_code(
        code=code,
        redirect_uri=cli_ctx.redirect_uri,
        code_verifier=verifier,
    )

    cached_token = CachedToken(
        access_token=token_response.access_token,
        refresh_token=token_response.refresh_token or "",
        expires_at=time.time() + token_response.expires_in,
        client_secret=cli_ctx.client_secret or None,
    )
    cache.save(cache_key_for(account), cached_token)


def _find_env_account(stores: _AuthStores, environment: str) -> AccountEntry | None:
    """Return the cached AccountEntry for a named environment, or None."""
    active_key = _active_key(stores)
    for key in stores.cache.keys():
        pref = stores.prefs.load(key)
        if pref is None or pref.environment != environment:
            continue
        parts = key.split("|", 1)
        if len(parts) != 2:
            continue
        return AccountEntry(
            cache_key=key,
            base_url=parts[0],
            client_id=parts[1],
            alias=pref.alias,
            environment=pref.environment,
            auth_base_override=pref.auth_base_override,
            is_active=key == active_key,
        )
    return None


def _try_refresh(
    cli_ctx: CliContext,
    entry: AccountEntry,
    token: CachedToken,
    cache: FileTokenCache,
) -> bool:
    """Attempt to refresh the cached token. Return True on success."""
    account = ResolvedAccount(base_url=entry.base_url, client_id=entry.client_id)
    secret = token.client_secret or ""
    refreshed_ctx = dataclasses.replace(cli_ctx, client_secret=secret)
    client = make_client_no_auth(refreshed_ctx, account)
    client.set_credentials(
        access_token=token.access_token,
        refresh_token=token.refresh_token,
        expires_in=0,
    )
    try:
        new_token_resp = client.refresh_access_token()
    except Exception as exc:
        _logger.info("token refresh failed; falling back to PKCE: %s", exc)
        return False

    new_cached = CachedToken(
        access_token=new_token_resp.access_token,
        refresh_token=new_token_resp.refresh_token or "",
        expires_at=time.time() + new_token_resp.expires_in,
        client_secret=secret or None,
    )
    cache.save(entry.cache_key, new_cached)
    return True


def _resolve_entry_endpoints(entry: AccountEntry) -> AuthEndpoints:
    if entry.environment:
        return resolve(Environment(entry.environment))
    if entry.auth_base_override:
        return resolve_custom(entry.auth_base_override)
    raise typer.BadParameter(
        "No environment configured for this account."
        " Re-authenticate via 'auth login --env …' or 'auth login --auth-base-url …'.",
        param_hint="'--env'",
    )


def _activate_or_pkce(
    cli_ctx: CliContext, entry: AccountEntry, stores: _AuthStores
) -> None:
    """Activate entry: use cached tokens if valid, refresh if stale, PKCE on failure."""
    cache = stores.cache
    token = cache.load(entry.cache_key)
    if token is not None and not token.is_expired():
        _set_active(stores, entry)
        print_success(f"Logged in as {entry.client_id} @ {entry.base_url}")
        return

    if token is not None and token.refresh_token:
        if _try_refresh(cli_ctx, entry, token, cache):
            _set_active(stores, entry)
            print_success(f"Logged in as {entry.client_id} @ {entry.base_url}")
            return

    endpoints = _resolve_entry_endpoints(entry)
    if token and token.client_secret:
        secret = token.client_secret
    else:
        secret = ""
    pkce_ctx = dataclasses.replace(cli_ctx, client_secret=secret)
    account = ResolvedAccount(base_url=entry.base_url, client_id=entry.client_id)
    _run_pkce(pkce_ctx, account, endpoints, cache)
    _set_active(stores, entry)
    print_success(f"Logged in as {entry.client_id} @ {entry.base_url}")


def _set_active(stores: _AuthStores, entry: AccountEntry) -> None:
    stores.active.save(
        ActiveAccount(base_url=entry.base_url, client_id=entry.client_id)
    )


@auth_app.command()
@cli_error_handler
def logout(  # noqa: WPS213
    ctx: typer.Context,
    all_accounts: bool = typer.Option(  # noqa: WPS404
        False, "--all", help="Log out all cached accounts."
    ),
) -> None:
    """Log out and remove cached tokens."""
    cli_ctx: CliContext = ctx.obj
    stores = _make_stores(cli_ctx)
    cache = stores.cache
    store = stores.active

    if all_accounts:
        for key in cache.keys():
            cache.delete(key)
        store.clear()
        print_success("Logged out of all accounts")
        return

    account = resolve_account(cli_ctx)
    if account is None:
        print_error("No account to log out of")
        raise typer.Exit(1)

    key = cache_key_for(account)
    if cache.load(key) is None:  # noqa: WPS441
        print_error(
            f"No cached credentials for {account.client_id} @ {account.base_url}"
        )
        raise typer.Exit(1)

    _try_server_revoke(cli_ctx)
    cache.delete(key)  # noqa: WPS441

    active = store.load()
    if (
        active
        and active.base_url == account.base_url
        and active.client_id == account.client_id
    ):
        store.clear()

    print_success(f"Logged out of {account.client_id} @ {account.base_url}")


@auth_app.command()
@cli_error_handler
def status(  # noqa: WPS213, WPS231
    ctx: typer.Context,
    all_accounts: bool = typer.Option(  # noqa: WPS404
        False, "--all", help="Show all cached accounts."
    ),
) -> None:
    """Show authentication status."""
    cli_ctx: CliContext = ctx.obj
    stores = _make_stores(cli_ctx)
    cache = stores.cache
    store = stores.active
    now = time.time()

    if all_accounts:
        keys = cache.keys()
        if not keys:
            _console.print("No cached accounts.")
            return
        table = Table(title="Cached Accounts")
        table.add_column("Account")
        table.add_column("Status")
        table.add_column("Expires")
        for key in keys:
            token = cache.load(key)
            if token is None:
                table.add_row(key, "[red]CORRUPT[/red]", "-")
                continue
            status_text = _token_status_text(token, now)
            expires_text = _expires_text(token, now)
            table.add_row(key, status_text, expires_text)
        _console.print(table)
        return

    active = store.load()
    if not active:
        _console.print("[yellow]NOT_LOGGED_IN[/yellow] — run 'smartbroker auth login'")
        return

    key = cache_key_for(
        ResolvedAccount(base_url=active.base_url, client_id=active.client_id)
    )
    token = cache.load(key)  # noqa: WPS441
    if token is None:
        _console.print(f"[bold]{active.client_id} @ {active.base_url}[/bold]")
        _console.print(
            "[yellow]NOT_LOGGED_IN[/yellow] — token cache missing or corrupt"
        )
        return

    _console.print(f"[bold]{active.client_id} @ {active.base_url}[/bold]")
    _console.print(f"Status: {_token_status_text(token, now)}")
    _console.print(f"Expires: {_expires_text(token, now)}")
    _console.print(f"Refresh token: {'present' if token.refresh_token else 'absent'}")


@auth_app.command(name="use")
@cli_error_handler
def use_account(
    ctx: typer.Context,
    selector: str = typer.Argument(  # noqa: WPS404
        help="Account key (base_url|client_id) to switch to."
    ),
) -> None:
    """Switch the active account pointer."""
    cli_ctx: CliContext = ctx.obj
    require_any_account(cli_ctx)
    stores = _make_stores(cli_ctx)
    cache = stores.cache
    store = stores.active

    if selector not in cache.keys():
        print_error(f"Account '{selector}' not found in cache")
        raise typer.Exit(1)

    parts = selector.split("|", 1)
    if len(parts) != 2:
        print_error(f"Invalid account key format: '{selector}'")
        raise typer.Exit(1)

    store.save(ActiveAccount(base_url=parts[0], client_id=parts[1]))
    print_success(f"Switched to {parts[1]} @ {parts[0]}")


@auth_app.command(name="list")
@cli_error_handler
def list_accounts(ctx: typer.Context) -> None:
    """List all cached accounts."""
    cli_ctx: CliContext = ctx.obj
    stores = _make_stores(cli_ctx)
    keys = stores.cache.keys()
    if not keys:
        _console.print("No cached accounts.")
        return
    active_key = _active_key(stores)
    for key in keys:
        entry = _entry_for_key(key, stores, active_key)
        label = key if entry is None else entry.display_label()
        prefix = "* " if key == active_key else "  "
        _console.print(f"{prefix}{label}")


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


def _try_server_revoke(ctx: CliContext) -> None:
    with contextlib.suppress(Exception):
        make_client(ctx).logout()
