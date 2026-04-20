"""Positions CLI subcommands — list and get."""

from typing import Optional

import typer
from rich.console import Console

from smartbroker_plus_api._cli._client_factory import make_client
from smartbroker_plus_api._cli._context import CliContext
from smartbroker_plus_api._cli._detail_renderers import register_detail_renderer
from smartbroker_plus_api._cli._error_handler import cli_error_handler
from smartbroker_plus_api._cli._output import ColumnDef, render
from smartbroker_plus_api._models._positions import Position
from smartbroker_plus_api._resources._positions import PositionListFilters

positions_app = typer.Typer(help="Position commands.")

_EMPTY_MARKER = "-"

_COLUMNS = (
    ColumnDef("ISIN", lambda row: row.isin),
    ColumnDef("Name", lambda row: row.asset_name),
    ColumnDef("Units", lambda row: row.units),
    ColumnDef(
        "PurchasePrice",
        lambda row: row.purchase_price_trade_currency or _EMPTY_MARKER,
    ),
    ColumnDef(
        "CurrentPrice",
        lambda row: row.current_price_trade_currency or _EMPTY_MARKER,
    ),
)

_WIDE_COLUMNS = (
    ColumnDef("PurchaseValue", lambda row: row.purchase_value or _EMPTY_MARKER),
    ColumnDef("Currency", lambda row: row.currency),
    ColumnDef("Type", lambda row: row.instrument_type.value),
)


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


register_detail_renderer(Position, _render_position_detail)


@positions_app.command(name="list")
@cli_error_handler
def list_positions(
    ctx: typer.Context,
    portfolio: str = typer.Option(..., "--portfolio", help="Portfolio ID."),
    account: Optional[str] = typer.Option(None, "--account", help="Account number."),
    page_offset: int = typer.Option(0, "--page-offset", help="Pagination offset."),
    page_size: int = typer.Option(20, "--page-size", help="Page size."),
) -> None:
    """List positions for a portfolio."""
    cli_ctx: CliContext = ctx.obj
    client = make_client(cli_ctx)
    filters = PositionListFilters(page_offset=page_offset, page_size=page_size)

    if account:
        positions = client.positions.get_positions_for_account(
            portfolio, account, filters=filters
        )
    else:
        positions = client.positions.get_positions(portfolio, filters=filters)

    render(
        cli_ctx.output_format,
        positions.items,
        _COLUMNS,
        title=f"Positions ({positions.total} total)",
        wide_columns=_WIDE_COLUMNS,
        detail_renderer=_render_position_detail,
    )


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
    positions = client.positions.get_positions(portfolio)
    match = None
    for pos in positions.items:
        if pos.isin == isin:
            match = pos
            break
    if match is None:
        from smartbroker_plus_api._exceptions import NotFoundError

        raise NotFoundError(f"Position {isin} not found")
    render(
        cli_ctx.output_format,
        match,
        _COLUMNS,
        title=f"Position {isin}",
        wide_columns=_WIDE_COLUMNS,
        detail_renderer=_render_position_detail,
    )
