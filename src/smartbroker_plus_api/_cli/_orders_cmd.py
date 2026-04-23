"""Orders CLI subcommands — list and get."""

from typing import Optional

import typer
from rich.console import Console

from smartbroker_plus_api._cli._client_factory import make_client
from smartbroker_plus_api._cli._context import CliContext
from smartbroker_plus_api._cli._error_handler import cli_error_handler
from smartbroker_plus_api._cli._output import (
    ColumnDef,
    ListView,
    render_detail,
    render_list,
)
from smartbroker_plus_api._exceptions import NotFoundError
from smartbroker_plus_api._models._common import OrderDirectionFilter, OrderStateScope
from smartbroker_plus_api._models._orders import Order
from smartbroker_plus_api._resources._orders_requests import OrderListFilters

orders_app = typer.Typer(help="Order management commands.")

_EMPTY_MARKER = "-"


def _render_order_detail(order: Order) -> None:
    console = Console()
    console.print("[bold]─── Identity ───[/bold]")
    console.print(f"  ID: {order.id}")
    console.print(f"  Number: {order.number}")
    console.print(f"  Status: {order.status.value}")
    console.print("[bold]─── Instrument ───[/bold]")
    console.print(f"  ISIN: {order.isin}")
    console.print(f"  Name: {order.asset_name}")
    console.print(f"  Type: {order.instrument_type.value}")
    console.print("[bold]─── Pricing ───[/bold]")
    console.print(f"  Direction: {order.direction.value}")
    console.print(f"  Model: {order.model.value}")
    console.print(f"  Units: {order.units}")
    console.print(f"  Limit: {order.limit or _EMPTY_MARKER}")
    console.print(f"  Stop Limit: {order.stop_limit or _EMPTY_MARKER}")
    console.print("[bold]─── Validity ───[/bold]")
    console.print(f"  Type: {order.validity_type.value}")
    console.print(f"  DateTime: {order.validity_date_time or _EMPTY_MARKER}")
    console.print("[bold]─── Fees ───[/bold]")
    console.print(f"  Fee: {order.fee or _EMPTY_MARKER}")


ORDER_VIEW: ListView[Order] = ListView(
    title="Orders",
    standard=(
        ColumnDef("ID", lambda row: row.id),
        ColumnDef("ISIN", lambda row: row.isin),
        ColumnDef("Name", lambda row: row.asset_name),
        ColumnDef("Direction", lambda row: row.direction.value),
        ColumnDef("Units", lambda row: row.units),
        ColumnDef("Model", lambda row: row.model.value),
        ColumnDef("Status", lambda row: row.status.value),
    ),
    wide=(
        ColumnDef("Exchange", lambda row: row.exchange),
        ColumnDef("Limit", lambda row: row.limit or _EMPTY_MARKER),
        ColumnDef("Created", lambda row: row.creation_date_time),
        ColumnDef("Currency", lambda row: row.trade_currency),
    ),
    detail=_render_order_detail,
)


@orders_app.command(name="list")
@cli_error_handler
def list_orders(
    ctx: typer.Context,
    portfolio: str = typer.Option(..., "--portfolio", help="Portfolio ID."),
    state: OrderStateScope = typer.Option(
        OrderStateScope.OPEN,
        "--state",
        case_sensitive=False,
        help="Scope: open, executed, or all.",
    ),
    isin: Optional[str] = typer.Option(None, "--isin", help="Filter by ISIN."),
    exchange: Optional[str] = typer.Option(
        None, "--exchange", help="Filter by exchange."
    ),
    page_offset: int = typer.Option(0, "--page-offset", help="Pagination offset."),
    page_size: int = typer.Option(20, "--page-size", help="Page size."),
) -> None:
    """List orders for a portfolio."""
    cli_ctx: CliContext = ctx.obj
    client = make_client(cli_ctx)
    filters = OrderListFilters(
        order_direction=OrderDirectionFilter.ALL,
        isin=isin,
        exchange=exchange,
        page_offset=page_offset,
        page_size=page_size,
    )
    orders = client.orders.list(portfolio, scope=state, filters=filters)
    render_list(cli_ctx, orders.items, total=orders.total, view=ORDER_VIEW)


@orders_app.command(name="get")
@cli_error_handler
def show_order(
    ctx: typer.Context,
    order_id: str = typer.Argument(help="The order ID."),
    portfolio: str = typer.Option(..., "--portfolio", help="Portfolio ID."),
) -> None:
    """Get a single order by ID."""
    cli_ctx: CliContext = ctx.obj
    client = make_client(cli_ctx)
    order = client.orders.find_by_id(portfolio, order_id)
    if order is None:
        raise NotFoundError(f"Order {order_id} not found")
    render_detail(cli_ctx, order, view=ORDER_VIEW)
