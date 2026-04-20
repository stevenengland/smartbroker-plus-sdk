"""Tradeability CLI subcommand — check."""

from typing import Optional

import typer
from rich.console import Console

from smartbroker_plus_api._cli._client_factory import make_client
from smartbroker_plus_api._cli._context import CliContext
from smartbroker_plus_api._cli._detail_renderers import register_detail_renderer
from smartbroker_plus_api._cli._error_handler import cli_error_handler
from smartbroker_plus_api._cli._output import ColumnDef, render
from smartbroker_plus_api._models._tradeability import Tradeability

tradeability_app = typer.Typer(help="Tradeability commands.")

_EMPTY_MARKER = "-"

_COLUMNS = (ColumnDef("Tradeable", lambda row: row.tradeable),)

_WIDE_COLUMNS = (
    ColumnDef(
        "BuyAuth",
        lambda row: row.buy.authorized if row.buy else _EMPTY_MARKER,
    ),
    ColumnDef(
        "SellAuth",
        lambda row: row.sell.authorized if row.sell else _EMPTY_MARKER,
    ),
)


def _render_tradeability_detail(trade: Tradeability) -> None:
    console = Console()
    console.print(f"[bold]Tradeable:[/bold] {trade.tradeable}")
    if trade.buy:
        console.print("[bold]─── Buy ───[/bold]")
        console.print(f"  Authorized: {trade.buy.authorized}")
        console.print(f"  Tradeable: {trade.buy.tradeable}")
        if trade.buy.asset_details:
            console.print(f"  Asset: {trade.buy.asset_details.name}")
        for exch in trade.buy.exchanges:
            console.print(f"  Exchange: {exch.display_name} ({exch.short_code})")
    if trade.sell:
        console.print("[bold]─── Sell ───[/bold]")
        console.print(f"  Authorized: {trade.sell.authorized}")
        console.print(f"  Tradeable: {trade.sell.tradeable}")


register_detail_renderer(Tradeability, _render_tradeability_detail)


@tradeability_app.command(name="check")
@cli_error_handler
def check_tradeability(
    ctx: typer.Context,
    portfolio: str = typer.Option(..., "--portfolio", help="Portfolio ID."),
    isin: str = typer.Option(..., "--isin", help="Instrument ISIN."),
    account: Optional[str] = typer.Option(
        None, "--account", help="Account ID (V2 only)."
    ),
) -> None:
    """Check instrument tradeability."""
    cli_ctx: CliContext = ctx.obj
    client = make_client(cli_ctx)
    tradeability = client.tradeability.check_tradeability(
        portfolio_id=portfolio,
        isin=isin,
        account_id=account,
    )
    render(
        cli_ctx.output_format,
        tradeability,
        _COLUMNS,
        title=f"Tradeability: {isin}",
        wide_columns=_WIDE_COLUMNS,
        detail_renderer=_render_tradeability_detail,
    )
