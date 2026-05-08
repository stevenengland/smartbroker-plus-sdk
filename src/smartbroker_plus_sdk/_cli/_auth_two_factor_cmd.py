"""``sbplus auth 2fa`` subcommands — manage 2FA tokens."""

import dataclasses
import time as time
from typing import Optional

import click
import typer
from rich.console import Console
from rich.table import Table
from typer.core import TyperCommand

from smartbroker_plus_sdk._auth._token_cache._cached_token import (
    CachedToken,
    CachedTwoFactorToken,
)
from smartbroker_plus_sdk._auth._two_factor_poll import (
    Return,
    Sleep,
    poll_flow,
)
from smartbroker_plus_sdk._auth._two_factor_token_source import (
    evict_two_factor_from_cache,
    persist_two_factor_into_cache,
    token_to_cached,
)
from smartbroker_plus_sdk._cli._account_resolver import (
    build_file_cache,
    cache_key_for,
    resolve_account,
)
from smartbroker_plus_sdk._cli._client_factory import make_client
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._error_handler import cli_error_handler
from smartbroker_plus_sdk._cli._factory import make_group
from smartbroker_plus_sdk._cli._output import print_error
from smartbroker_plus_sdk._client import SmartbrokerClient
from smartbroker_plus_sdk._exceptions import (
    AuthenticationError,
    NotFoundError,
    TwoFactorError,
    TwoFactorTokenExpiredError,
)
from smartbroker_plus_sdk._models._auth import ApprovalRequiredError, Token, TokenStatus

two_fa_app = make_group(help="2FA token commands.")

_console = Console()

_LOGIN_POINTER = "No active bearer token. Run 'sbplus auth login' to sign in first."

_DEFAULT_WAIT_TIMEOUT = 300
_POLL_INTERVAL = 2.0
_WAIT_FLAG = "--wait"


def _is_bare_wait(args: list[str], idx: int) -> bool:
    if args[idx] != _WAIT_FLAG:
        return False
    nxt_idx = idx + 1
    if nxt_idx >= len(args):
        return True
    return args[nxt_idx].startswith("-")


def _normalize_optional_wait(args: list[str]) -> list[str]:
    """Rewrite bare ``--wait`` to ``--wait=<default>`` for click parsing.

    Click cannot natively express an option with an optional value, so
    bare ``--wait`` is rewritten to ``--wait=<_DEFAULT_WAIT_TIMEOUT>``
    before parsing. ``--wait=N`` and ``--wait N`` continue to honour N.
    """
    out: list[str] = []
    for idx, arg in enumerate(args):
        if _is_bare_wait(args, idx):
            out.append(f"{_WAIT_FLAG}={_DEFAULT_WAIT_TIMEOUT}")
        else:
            out.append(arg)
    return out


class _WaitNormalisingCommand(TyperCommand):
    """TyperCommand that pre-rewrites bare ``--wait`` to its default value."""

    def parse_args(self, ctx: click.Context, args: list[str]) -> list[str]:
        return super().parse_args(ctx, _normalize_optional_wait(list(args)))


@two_fa_app.command(name="create", cls=_WaitNormalisingCommand)
@cli_error_handler
def create(
    ctx: typer.Context,
    wait: Optional[int] = typer.Option(
        None,
        _WAIT_FLAG,
        help=(
            "Block polling until the token is APPROVED or N seconds elapse."
            f" Bare --wait defaults to {_DEFAULT_WAIT_TIMEOUT};"
            " use --wait=N to override."
        ),
    ),
) -> None:
    """Create a new 2FA token and persist it nested on the cached bearer."""
    cli_ctx: CliContext = ctx.obj

    bearer = _load_cached_bearer(cli_ctx)
    if bearer is None:
        print_error(_LOGIN_POINTER)
        raise typer.Exit(1)

    client = make_client(cli_ctx)
    bearer_token = client.get_valid_access_token()
    minted = client._two_factor.create_token(bearer_token)
    if isinstance(minted, ApprovalRequiredError):
        raise TwoFactorError("Device-bound token requires approval")

    cached_two_factor = token_to_cached(minted)
    _persist(cli_ctx, bearer, cached_two_factor)

    _console.print(f"id: {cached_two_factor.id}")
    _console.print(f"status: {cached_two_factor.status}")

    if wait is None:
        return

    _poll_for_approval(client, minted, bearer_token, float(wait))
    final_cached = token_to_cached(minted, status_override=TokenStatus.APPROVED.value)
    _persist(cli_ctx, bearer, final_cached)
    _console.print(f"status: {final_cached.status}")


@two_fa_app.command(name="status")
@cli_error_handler
def status(ctx: typer.Context) -> None:
    """Show cached 2FA token status alongside bearer status."""
    cli_ctx: CliContext = ctx.obj

    bearer = _load_cached_bearer(cli_ctx)
    if bearer is None:
        print_error(_LOGIN_POINTER)
        raise typer.Exit(1)

    now = time.time()
    expires_in = int(bearer.expires_at - now)
    bearer_valid = expires_in > 0
    bearer_status = "VALID" if bearer_valid else "EXPIRED"

    two_factor = bearer.two_factor
    if two_factor is None:
        table = Table(title="2FA Token Status")
        table.add_column("Field")
        table.add_column("Value")
        table.add_row("Bearer status", bearer_status)
        table.add_row("Bearer expires in", f"{max(expires_in, 0)}s")
        table.add_row("2FA token", "no 2FA token cached")
        _console.print(table)
        return

    refreshed = False

    if not bearer_valid:
        _console.print("bearer token invalid; 2FA status was not refreshed")
    elif two_factor.status == TokenStatus.PENDING.value:
        client = make_client(cli_ctx)
        bearer_token = client.get_valid_access_token()
        try:
            new_status = client._two_factor.get_token_status(
                two_factor.id, bearer_token
            )
        except TwoFactorTokenExpiredError:
            account = resolve_account(cli_ctx)
            if account is not None:
                cache = build_file_cache(cli_ctx)
                evict_two_factor_from_cache(cache, cache_key_for(account), bearer)
                _console.print("2FA token expired server-side; cleared from cache")
            raise typer.Exit(0)
        updated = dataclasses.replace(two_factor, status=new_status.value)
        account = resolve_account(cli_ctx)
        if account is not None:
            cache = build_file_cache(cli_ctx)
            persist_two_factor_into_cache(
                cache, cache_key_for(account), bearer, updated
            )
        two_factor = updated
        refreshed = account is not None

    table = Table(title="2FA Token Status")
    table.add_column("Field")
    table.add_column("Value")
    table.add_row("Bearer status", bearer_status)
    table.add_row("Bearer expires in", f"{max(expires_in, 0)}s")
    tte = int(two_factor.exp - now)
    table.add_row("2FA id", two_factor.id)
    table.add_row("2FA status", two_factor.status)
    table.add_row("2FA iat", str(two_factor.iat))
    table.add_row("2FA exp", str(two_factor.exp))
    table.add_row("2FA time-to-expiry", f"{max(tte, 0)}s")
    _console.print(table)

    if cli_ctx.verbose >= 1:
        if refreshed:
            _console.print("(refreshed from token-service)")
        elif not bearer_valid:
            _console.print("(cache only — bearer invalid)")

    client = make_client(cli_ctx)
    pending = client.transactions.list_pending()
    if len(pending) > 0:
        _console.print(
            f"{len(pending)} pending transactions — sbplus transactions list-pending"
        )


@two_fa_app.command(name="refresh")
@cli_error_handler
def refresh(ctx: typer.Context) -> None:
    """Refresh the cached 2FA token via PATCH and persist the new expiry."""
    cli_ctx: CliContext = ctx.obj

    bearer = _load_cached_bearer(cli_ctx)
    if bearer is None:
        print_error(_LOGIN_POINTER)
        raise typer.Exit(1)

    if bearer.two_factor is None:
        print_error("No cached 2FA token. Run 'sbplus auth 2fa create' first.")
        raise typer.Exit(1)

    client = make_client(cli_ctx)
    bearer_token = client.get_valid_access_token()

    try:
        new_token = client._two_factor.refresh_token(bearer.two_factor.id, bearer_token)
    except (NotFoundError, AuthenticationError) as exc:
        if isinstance(exc, NotFoundError):
            print_error(
                "2FA token not found (already expired or consumed)."
                " Run 'sbplus auth 2fa create' to mint a new one."
            )
        else:
            print_error(
                "2FA token refresh rejected (401). Token may have been invalidated."
            )
        raise typer.Exit(1)

    cached_two_factor = token_to_cached(new_token)
    _persist(cli_ctx, bearer, cached_two_factor)
    _console.print(f"Refreshed. New expiry: {cached_two_factor.exp}")


def _load_cached_bearer(cli_ctx: CliContext) -> Optional[CachedToken]:
    account = resolve_account(cli_ctx)
    if account is None:
        return None
    cache = build_file_cache(cli_ctx)
    return cache.load(cache_key_for(account))


def _persist(
    cli_ctx: CliContext,
    bearer: CachedToken,
    two_factor: CachedTwoFactorToken,
) -> None:
    account = resolve_account(cli_ctx)
    if account is None:
        return
    cache = build_file_cache(cli_ctx)
    persist_two_factor_into_cache(cache, cache_key_for(account), bearer, two_factor)


def _poll_for_approval(
    client: SmartbrokerClient,
    token: Token,
    bearer_token: str,
    timeout: float,
) -> None:
    """Drive ``poll_flow`` to APPROVED, sharing semantics with the source.

    Raises:
        TwoFactorError: On approval timeout or terminal status.
        TwoFactorTokenExpiredError: When the token's own expiry is hit.
    """
    gen = poll_flow(token, _POLL_INTERVAL, timeout)
    action = next(gen)
    while not isinstance(action, Return):
        if isinstance(action, Sleep):
            time.sleep(action.delay)
            action = gen.send(None)
        else:
            action = gen.send(
                client._two_factor.get_token_status(action.token_id, bearer_token)
            )
