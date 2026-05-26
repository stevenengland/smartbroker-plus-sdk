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
from smartbroker_plus_sdk._cli._credential import key_for
from smartbroker_plus_sdk._cli._credential_gate import require_active_credential
from smartbroker_plus_sdk._cli._credential_resolver import (
    build_file_cache,
    resolve_credential,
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
    wait: Optional[int] = typer.Option(  # noqa: WPS404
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
    minted = client.two_factor.create_token(bearer_token)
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


def _refresh_pending_two_factor(
    cli_ctx: CliContext,
    bearer: CachedToken,
    two_factor: CachedTwoFactorToken,
) -> tuple[CachedTwoFactorToken, bool]:
    """Refresh a PENDING 2FA token from the server.

    Returns the (possibly updated) token and whether it was refreshed.
    Raises typer.Exit(0) if the server-side token has expired.
    """
    client = make_client(cli_ctx)
    bearer_token = client.get_valid_access_token()
    try:
        new_status = client.two_factor.get_token_status(two_factor.id, bearer_token)
    except TwoFactorTokenExpiredError:
        credential = resolve_credential(cli_ctx)
        if credential is not None:
            cache = build_file_cache(cli_ctx)
            evict_two_factor_from_cache(cache, key_for(credential), bearer)
            _console.print("2FA token expired server-side; cleared from cache")
        raise typer.Exit(0)
    updated = dataclasses.replace(two_factor, status=new_status.value)
    credential = resolve_credential(cli_ctx)
    if credential is not None:
        cache = build_file_cache(cli_ctx)
        persist_two_factor_into_cache(cache, key_for(credential), bearer, updated)
    return updated, credential is not None


def _status_rows(
    bearer_status: str,
    expires_in: int,
    two_factor: Optional[CachedTwoFactorToken],
    now: float,
) -> list[tuple[str, str]]:
    """Build the table rows for 2FA status display."""
    rows = [
        ("Bearer status", bearer_status),
        ("Bearer expires in", f"{max(expires_in, 0)}s"),
    ]
    if two_factor is None:
        rows.append(("2FA token", "no 2FA token cached"))
        return rows
    tte = int(two_factor.exp - now)
    rows.extend(
        [
            ("2FA id", two_factor.id),
            ("2FA status", two_factor.status),
            ("2FA iat", str(two_factor.iat)),
            ("2FA exp", str(two_factor.exp)),
            ("2FA time-to-expiry", f"{max(tte, 0)}s"),
        ]
    )
    return rows


def _print_status_table(
    bearer_status: str,
    expires_in: int,
    two_factor: Optional[CachedTwoFactorToken],
    now: float,
) -> None:
    """Render the 2FA status table to the console."""
    table = Table(title="2FA Token Status")
    table.add_column("Field")
    table.add_column("Value")
    for label, cell_value in _status_rows(bearer_status, expires_in, two_factor, now):
        table.add_row(label, cell_value)
    _console.print(table)


@two_fa_app.command(name="status")
@cli_error_handler
def status(ctx: typer.Context) -> None:
    """Show cached 2FA token status alongside bearer status."""
    cli_ctx: CliContext = ctx.obj

    require_active_credential(cli_ctx)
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
        _print_status_table(bearer_status, expires_in, None, now)
        return

    refreshed = False

    if not bearer_valid:
        _console.print("bearer token invalid; 2FA status was not refreshed")
    elif two_factor.status == TokenStatus.PENDING.value:
        two_factor, refreshed = _refresh_pending_two_factor(cli_ctx, bearer, two_factor)

    _print_status_table(bearer_status, expires_in, two_factor, now)
    _print_verbose_hint(cli_ctx, refreshed, bearer_valid)
    _print_pending_transactions(cli_ctx)


def _print_verbose_hint(
    cli_ctx: CliContext, refreshed: bool, bearer_valid: bool
) -> None:
    if cli_ctx.verbose < 1:
        return
    if refreshed:
        _console.print("(refreshed from token-service)")
    elif not bearer_valid:
        _console.print("(cache only — bearer invalid)")


def _print_pending_transactions(cli_ctx: CliContext) -> None:
    client = make_client(cli_ctx)
    pending = client.transactions.list_pending()
    if pending:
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
        new_token = client.two_factor.refresh_token(bearer.two_factor.id, bearer_token)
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
    credential = resolve_credential(cli_ctx)
    if credential is None:
        return None
    cache = build_file_cache(cli_ctx)
    return cache.load(key_for(credential))


def _persist(
    cli_ctx: CliContext,
    bearer: CachedToken,
    two_factor: CachedTwoFactorToken,
) -> None:
    credential = resolve_credential(cli_ctx)
    if credential is None:
        return
    cache = build_file_cache(cli_ctx)
    persist_two_factor_into_cache(cache, key_for(credential), bearer, two_factor)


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
                client.two_factor.get_token_status(action.token_id, bearer_token)
            )
