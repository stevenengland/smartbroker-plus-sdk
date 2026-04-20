"""Portfolios CLI subcommands — list and get."""

import typer
from rich.console import Console

from smartbroker_plus_api._cli._client_factory import make_client
from smartbroker_plus_api._cli._context import CliContext
from smartbroker_plus_api._cli._detail_renderers import register_detail_renderer
from smartbroker_plus_api._cli._error_handler import cli_error_handler
from smartbroker_plus_api._cli._output import ColumnDef, render
from smartbroker_plus_api._models._portfolios import Portfolio

portfolios_app = typer.Typer(help="Portfolio commands.")

_COLUMNS = (
    ColumnDef("ID", lambda row: row.id),
    ColumnDef("Name", lambda row: row.portfolio_name),
    ColumnDef("Type", lambda row: row.portfolio_type.value),
    ColumnDef("Trading", lambda row: row.trading_allowed),
)

_WIDE_COLUMNS = (
    ColumnDef("Currency", lambda row: row.currency),
    ColumnDef("Value", lambda row: row.total_value or "-"),
    ColumnDef("BuyingPower", lambda row: row.total_buying_power or "-"),
)

_EMPTY_MARKER = "-"


def _render_portfolio_detail(portfolio: Portfolio) -> None:
    console = Console()
    console.print("[bold]─── Identity ───[/bold]")
    console.print(f"  ID: {portfolio.id}")
    console.print(f"  Name: {portfolio.portfolio_name}")
    console.print(f"  Type: {portfolio.portfolio_type.value}")
    console.print("[bold]─── Accounts ───[/bold]")
    for acct in portfolio.accounts:
        console.print(f"  IBAN: {acct.iban or _EMPTY_MARKER}")
        console.print(f"    Currency: {acct.account_currency or _EMPTY_MARKER}")
        console.print(f"    BuyingPower: {acct.buying_power or _EMPTY_MARKER}")


register_detail_renderer(Portfolio, _render_portfolio_detail)


@portfolios_app.command(name="list")
@cli_error_handler
def list_portfolios(ctx: typer.Context) -> None:
    """List all portfolios."""
    cli_ctx: CliContext = ctx.obj
    client = make_client(cli_ctx)
    portfolios = client.portfolios.get_portfolios()
    render(
        cli_ctx.output_format,
        portfolios,
        _COLUMNS,
        title="Portfolios",
        wide_columns=_WIDE_COLUMNS,
        detail_renderer=_render_portfolio_detail,
    )


@portfolios_app.command(name="get")
@cli_error_handler
def show_portfolio(
    ctx: typer.Context,
    portfolio_id: str = typer.Argument(help="Portfolio ID."),
) -> None:
    """Get a single portfolio by ID."""
    cli_ctx: CliContext = ctx.obj
    client = make_client(cli_ctx)
    portfolios = client.portfolios.get_portfolios()
    match = None
    for portfolio in portfolios:
        if portfolio.id == portfolio_id:
            match = portfolio
            break
    if match is None:
        from smartbroker_plus_api._exceptions import NotFoundError

        raise NotFoundError(f"Portfolio {portfolio_id} not found")
    render(
        cli_ctx.output_format,
        match,
        _COLUMNS,
        title=f"Portfolio {portfolio_id}",
        wide_columns=_WIDE_COLUMNS,
        detail_renderer=_render_portfolio_detail,
    )
