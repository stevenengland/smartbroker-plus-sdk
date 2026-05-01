"""Auth CLI subcommands — login, logout, status, use, list."""

import dataclasses
import time
from typing import Optional

import typer
from rich.console import Console
from rich.table import Table

from smartbroker_plus_sdk import ActiveAccount, CachedToken
from smartbroker_plus_sdk._auth._oauth import (
    build_authorize_url,
    generate_code_challenge,
    generate_code_verifier,
)
from smartbroker_plus_sdk._auth._account_prefs import AccountPreferences
from smartbroker_plus_sdk._cli._account_resolver import (
    ResolvedAccount,
    build_active_store,
    build_file_cache,
    build_prefs_store,
    cache_key_for,
    resolve_account,
)
from smartbroker_plus_sdk._cli._client_factory import make_client, make_client_no_auth
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._environments import Environment, resolve, resolve_custom
from smartbroker_plus_sdk._cli._error_handler import cli_error_handler
from smartbroker_plus_sdk._cli._oauth_browser import wait_for_authorization_code
from smartbroker_plus_sdk._cli._output import print_error, print_success
from smartbroker_plus_sdk._cli._prompts import prompt_if_missing

auth_app = typer.Typer(help="Authentication commands.")

_console = Console()
_err = Console(stderr=True)


@auth_app.command()
@cli_error_handler
def login(
    ctx: typer.Context,
    env: Optional[Environment] = typer.Option(
        None,
        "--env",
        help="Deployment environment (sand or prod). Overrides the global --env option.",
    ),
) -> None:
    """Log in via OAuth2 PKCE browser flow."""
    cli_ctx: CliContext = ctx.obj
    if env is not None:
        cli_ctx = dataclasses.replace(cli_ctx, environment=env.value)

    is_custom = bool(cli_ctx.auth_base_override)

    if not is_custom and not cli_ctx.environment:
        chosen_env = typer.prompt("Environment [sand/prod]", default="prod")
        cli_ctx = dataclasses.replace(cli_ctx, environment=chosen_env)

    if cli_ctx.environment:
        try:
            Environment(cli_ctx.environment)
        except ValueError:
            valid = ", ".join(env_item.value for env_item in Environment)
            raise typer.BadParameter(
                f"'{cli_ctx.environment}' is not a valid environment. Choose from: {valid}",
                param_hint="'--env'",
            )

    if is_custom:
        endpoints = resolve_custom(cli_ctx.auth_base_override)
    else:
        endpoints = resolve(Environment(cli_ctx.environment))

    if is_custom:
        base_url = prompt_if_missing(cli_ctx.base_url or None, "Base URL")
    else:
        base_url = cli_ctx.base_url or endpoints.api_base_url

    client_id = prompt_if_missing(cli_ctx.client_id or None, "Client ID")
    client_secret = prompt_if_missing(
        cli_ctx.client_secret or None, "Client secret", secret=True
    )
    account = ResolvedAccount(base_url=base_url, client_id=client_id)

    cache = build_file_cache(cli_ctx)
    key = cache_key_for(account)
    if cache.load(key) is None:
        from smartbroker_plus_sdk import resolve_cache_dir

        cache_dir = resolve_cache_dir(flag_value=cli_ctx.cache_dir)
        tokens_path = str(cache_dir / "tokens.json")
        confirmed = typer.confirm(
            f"Credentials will be stored at {tokens_path}. Continue?",
            default=True,
        )
        if not confirmed:
            raise typer.Exit(1)

    resolved_ctx = dataclasses.replace(cli_ctx, client_secret=client_secret)
    client = make_client_no_auth(resolved_ctx, account)

    verifier = generate_code_verifier()
    challenge = generate_code_challenge(verifier)
    state = generate_code_verifier()

    auth_url = build_authorize_url(
        auth_base=endpoints.auth_url,
        client_id=client_id,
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
    )
    cache.save(key, cached_token)

    prefs_store = build_prefs_store(cli_ctx)
    if is_custom:
        prefs = AccountPreferences(
            schema_version=1,
            environment=None,
            auth_base_override=cli_ctx.auth_base_override,
        )
    else:
        prefs = AccountPreferences(
            schema_version=1,
            environment=cli_ctx.environment,
            auth_base_override=None,
        )
    prefs_store.save(key, prefs)

    store = build_active_store(cli_ctx)
    store.save(ActiveAccount(base_url=base_url, client_id=client_id))

    print_success(f"Logged in as {client_id} @ {base_url}")


@auth_app.command()
@cli_error_handler
def logout(
    ctx: typer.Context,
    all_accounts: bool = typer.Option(
        False, "--all", help="Log out all cached accounts."
    ),
) -> None:
    """Log out and remove cached tokens."""
    cli_ctx: CliContext = ctx.obj
    cache = build_file_cache(cli_ctx)
    store = build_active_store(cli_ctx)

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
    if cache.load(key) is None:
        print_error(
            f"No cached credentials for {account.client_id} @ {account.base_url}"
        )
        raise typer.Exit(1)

    _try_server_revoke(cli_ctx)
    cache.delete(key)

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
def status(
    ctx: typer.Context,
    all_accounts: bool = typer.Option(False, "--all", help="Show all cached accounts."),
) -> None:
    """Show authentication status."""
    cli_ctx: CliContext = ctx.obj
    cache = build_file_cache(cli_ctx)
    store = build_active_store(cli_ctx)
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
    token = cache.load(key)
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
    selector: str = typer.Argument(
        help="Account key (base_url|client_id) to switch to."
    ),
) -> None:
    """Switch the active account pointer."""
    cli_ctx: CliContext = ctx.obj
    cache = build_file_cache(cli_ctx)
    store = build_active_store(cli_ctx)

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
    cache = build_file_cache(cli_ctx)
    keys = cache.keys()
    if not keys:
        _console.print("No cached accounts.")
        return
    active = build_active_store(cli_ctx).load()
    active_key = (
        cache_key_for(
            ResolvedAccount(base_url=active.base_url, client_id=active.client_id)
        )
        if active
        else None
    )
    for key in keys:
        prefix = "* " if key == active_key else "  "
        _console.print(f"{prefix}{key}")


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
    try:
        make_client(ctx).logout()
    except Exception:
        pass
