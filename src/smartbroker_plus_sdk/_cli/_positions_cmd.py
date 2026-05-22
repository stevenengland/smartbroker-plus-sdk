"""Positions CLI subcommands — list, get, and for-account."""

from typing import Optional

import typer
from rich.console import Console

from smartbroker_plus_sdk._cli._client_factory import make_client
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._error_handler import cli_error_handler
from smartbroker_plus_sdk._cli._factory import make_group
from smartbroker_plus_sdk._cli._output import (
    ColumnDef,
    ListView,
    render_detail,
    render_list,
)
from smartbroker_plus_sdk._cli._options import account_option, page_size_option
from smartbroker_plus_sdk._cli._prompts import prompt_if_missing
from smartbroker_plus_sdk._models._paging import Paging
from smartbroker_plus_sdk.trading import Position, PositionListFilters

positions_app = make_group(help="Position commands.")

_EMPTY_MARKER = "-"


def _render_position_detail(position: Position) -> None:
    console = Console()
    console.print(f"[bold]ISIN:[/bold] {position.isin}")
    console.print(f"[bold]Name:[/bold] {position.asset_name}")
    console.print(f"[bold]Units:[/bold] {position.units}")
    console.print(f"[bold]Currency:[/bold] {position.currency}")
    console.print(
        f"[bold]PurchasePrice:[/bold] "
        f"{position.purchase_price_trade_currency or _EMPTY_MARKER}"
    )
    console.print(
        f"[bold]CurrentPrice:[/bold] "
        f"{position.current_price_trade_currency or _EMPTY_MARKER}"
    )
    console.print(f"[bold]MarketValue:[/bold] {position.market_value or _EMPTY_MARKER}")


POSITION_VIEW: ListView[Position] = ListView(
    title="Positions",
    standard=(
        ColumnDef("ISIN", lambda row: row.isin),
        ColumnDef("Name", lambda row: row.asset_name),
        ColumnDef("Units", lambda row: row.units),
        ColumnDef(
            "Purchase Price",
            lambda row: row.purchase_price_trade_currency or _EMPTY_MARKER,
        ),
        ColumnDef(
            "Current Price",
            lambda row: row.current_price_trade_currency or _EMPTY_MARKER,
        ),
    ),
    wide=(
        ColumnDef("Purchase Value", lambda row: row.purchase_value or _EMPTY_MARKER),
        ColumnDef("Currency", lambda row: row.currency),
        ColumnDef("Type", lambda row: row.instrument_type.value),
        ColumnDef(
            "Asset Short Code", lambda row: row.asset_short_code or _EMPTY_MARKER
        ),
        ColumnDef("Market Value", lambda row: row.market_value or _EMPTY_MARKER),
        ColumnDef("Profit/Loss Abs", lambda row: row.profit_loss_abs or _EMPTY_MARKER),
        ColumnDef("Profit/Loss Rel", lambda row: row.profit_loss_rel or _EMPTY_MARKER),
    ),
    detail=_render_position_detail,
)


@positions_app.command(name="list")
@cli_error_handler
def list_positions(
    ctx: typer.Context,
    portfolio: str = typer.Option(..., "--portfolio", help="Portfolio ID."),
    account_number: Optional[str] = account_option(
        help=(
            "Account number. Use Portfolio.security_accounts[].accountNumber "
            "or Portfolio.crypto_accounts[].accountNumber."
        ),
    ),
    page_offset: int = typer.Option(
        1, "--page-offset", help="Pagination offset (1-based)."
    ),
    page_size: int = page_size_option(),
) -> None:
    """List positions for a portfolio."""
    cli_ctx: CliContext = ctx.obj
    client = make_client(cli_ctx)
    filters = PositionListFilters(
        paging=Paging(page_offset=page_offset, page_size=page_size)
    )

    if account_number:
        positions = client.positions.get_positions_for_account(
            portfolio, account_number, filters=filters
        )
    else:
        positions = client.positions.get_positions(portfolio, filters=filters)

    render_list(cli_ctx, positions.items, total=positions.total, view=POSITION_VIEW)


@positions_app.command(name="get")
@cli_error_handler
def show_position(
    ctx: typer.Context,
    isin: str = typer.Argument(help="Position ISIN."),
    portfolio: str = typer.Option(..., "--portfolio", help="Portfolio ID."),
) -> None:
    """Get a single position by ISIN."""
    cli_ctx: CliContext = ctx.obj
    client = make_client(cli_ctx)
    match = next(
        (
            position
            for position in client.positions.iter_all(portfolio)
            if position.isin == isin
        ),
        None,
    )
    if match is None:
        from smartbroker_plus_sdk._exceptions import NotFoundError

        raise NotFoundError(f"No position with ISIN {isin} found.")
    render_detail(cli_ctx, match, view=POSITION_VIEW)


@positions_app.command(name="for-account")
@cli_error_handler
def list_positions_for_account(
    ctx: typer.Context,
    account_number: str = typer.Argument(
        help="Account number. Use Portfolio.security_accounts[].accountNumber or Portfolio.crypto_accounts[].accountNumber."
    ),
    portfolio_id: Optional[str] = typer.Option(
        None, "--portfolio-id", help="Portfolio ID."
    ),
    page_offset: int = typer.Option(
        1, "--page-offset", help="Pagination offset (1-based)."
    ),
    page_size: int = page_size_option(),
) -> None:
    """List positions scoped to a specific account within a portfolio."""
    cli_ctx: CliContext = ctx.obj
    resolved_portfolio_id = prompt_if_missing(portfolio_id, "Portfolio ID")
    client = make_client(cli_ctx)
    filters = PositionListFilters(
        paging=Paging(page_offset=page_offset, page_size=page_size)
    )
    positions = client.positions.get_positions_for_account(
        resolved_portfolio_id, account_number, filters=filters
    )
    render_list(cli_ctx, positions.items, total=positions.total, view=POSITION_VIEW)
