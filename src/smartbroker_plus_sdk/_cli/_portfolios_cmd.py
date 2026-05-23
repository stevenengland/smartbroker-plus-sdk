"""Portfolios CLI subcommands — list and get."""

import typer
from rich.console import Console

from smartbroker_plus_sdk._cli._client_factory import make_client
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._error_handler import cli_error_handler
from smartbroker_plus_sdk._cli._factory import make_group
from smartbroker_plus_sdk._cli._options import portfolio_option
from smartbroker_plus_sdk._cli._output import (
    ColumnDef,
    ListView,
    render_detail,
    render_list,
)
from smartbroker_plus_sdk._models._portfolios import Portfolio

portfolios_app = make_group(help="Portfolio commands.")

_EMPTY_MARKER = "-"


def _render_portfolio_detail(portfolio: Portfolio) -> None:
    console = Console()
    console.print("[bold]─── Identity ───[/bold]")
    console.print(f"  ID: {portfolio.id}")
    console.print(f"  Name: {portfolio.portfolio_name}")
    console.print(f"  Type: {portfolio.portfolio_type.value}")
    console.print("[bold]─── Accounts ───[/bold]")
    for acct in portfolio.accounts:
        console.print(f"  AccountId: {acct.account_id or _EMPTY_MARKER}")
        console.print(f"    IBAN: {acct.iban or _EMPTY_MARKER}")
        console.print(f"    Currency: {acct.account_currency or _EMPTY_MARKER}")
        console.print(f"    BuyingPower: {acct.buying_power or _EMPTY_MARKER}")
    if portfolio.security_accounts:
        console.print("[bold]─── Security Accounts ───[/bold]")
        for sec in portfolio.security_accounts:
            console.print(f"  AccountNumber: {sec.account_number or _EMPTY_MARKER}")
    if portfolio.crypto_accounts:
        console.print("[bold]─── Crypto Accounts ───[/bold]")
        for cry in portfolio.crypto_accounts:
            console.print(f"  AccountNumber: {cry.account_number or _EMPTY_MARKER}")


PORTFOLIO_VIEW: ListView[Portfolio] = ListView(
    title="Portfolios",
    standard=(
        ColumnDef("ID", lambda row: row.id),
        ColumnDef("Name", lambda row: row.portfolio_name),
        ColumnDef("Type", lambda row: row.portfolio_type.value),
        ColumnDef("Trading", lambda row: row.trading_allowed),
    ),
    wide=(
        ColumnDef("Currency", lambda row: row.currency),
        ColumnDef("Value", lambda row: row.total_value or _EMPTY_MARKER),
        ColumnDef("Buying Power", lambda row: row.total_buying_power or _EMPTY_MARKER),
        ColumnDef("Owner", lambda row: f"{row.first_name} {row.last_name}"),
        ColumnDef("Abs Change", lambda row: row.abs_change or _EMPTY_MARKER),
        ColumnDef("Rel Change", lambda row: row.rel_change or _EMPTY_MARKER),
        ColumnDef("Abs Change Day", lambda row: row.abs_change_day or _EMPTY_MARKER),
        ColumnDef("Rel Change Day", lambda row: row.rel_change_day or _EMPTY_MARKER),
    ),
    detail=_render_portfolio_detail,
)


@portfolios_app.command(name="list")
@cli_error_handler
def list_portfolios(ctx: typer.Context) -> None:
    """List all portfolios."""
    cli_ctx: CliContext = ctx.obj
    client = make_client(cli_ctx)
    portfolios = client.portfolios.get_portfolios()
    render_list(cli_ctx, portfolios, total=len(portfolios), view=PORTFOLIO_VIEW)


@portfolios_app.command(name="get")
@cli_error_handler
def show_portfolio(
    ctx: typer.Context,
    portfolio: str = portfolio_option(),
) -> None:
    """Get a single portfolio by ID."""
    cli_ctx: CliContext = ctx.obj
    client = make_client(cli_ctx)
    portfolios = client.portfolios.get_portfolios()
    match = next((pf for pf in portfolios if pf.id == portfolio), None)
    if match is None:
        from smartbroker_plus_sdk._exceptions import NotFoundError

        raise NotFoundError(f"No portfolio with id {portfolio} found.")
    render_detail(cli_ctx, match, view=PORTFOLIO_VIEW)
