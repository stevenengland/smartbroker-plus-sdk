"""Orders CLI subcommands — list and get."""

from typing import Optional

import typer
from rich.console import Console

from smartbroker_plus_api._cli._client_factory import make_client
from smartbroker_plus_api._cli._context import CliContext
from smartbroker_plus_api._cli._detail_renderers import register_detail_renderer
from smartbroker_plus_api._cli._error_handler import cli_error_handler
from smartbroker_plus_api._cli._output import ColumnDef, render
from smartbroker_plus_api._exceptions import NotFoundError
from smartbroker_plus_api._models._common import OrderDirectionFilter, OrderStateScope
from smartbroker_plus_api._models._orders import Order
from smartbroker_plus_api._resources._orders_requests import OrderListFilters
from smartbroker_plus_api._client import SmartbrokerClient

orders_app = typer.Typer(help="Order management commands.")

_EMPTY_MARKER = "-"
_SEARCH_PAGE_SIZE = 100

_ORDER_COLUMNS = (
    ColumnDef("ID", lambda row: row.id),
    ColumnDef("ISIN", lambda row: row.isin),
    ColumnDef("Name", lambda row: row.asset_name),
    ColumnDef("Direction", lambda row: row.direction.value),
    ColumnDef("Units", lambda row: row.units),
    ColumnDef("Model", lambda row: row.model.value),
    ColumnDef("Status", lambda row: row.status.value),
)

_ORDER_WIDE_COLUMNS = (
    ColumnDef("Exchange", lambda row: row.exchange),
    ColumnDef("Limit", lambda row: row.limit or _EMPTY_MARKER),
    ColumnDef("Created", lambda row: row.creation_date_time),
    ColumnDef("Currency", lambda row: row.trade_currency),
)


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


register_detail_renderer(Order, _render_order_detail)


@orders_app.command(name="list")
@cli_error_handler
def list_orders(
    ctx: typer.Context,
    portfolio: str = typer.Option(..., "--portfolio", help="Portfolio ID."),
    open_orders: bool = typer.Option(
        False, "--open", help="Show open orders (default)."
    ),
    executed: bool = typer.Option(False, "--executed", help="Show executed orders."),
    all_orders: bool = typer.Option(False, "--all", help="Show all orders."),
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

    if all_orders:
        scope = OrderStateScope.ALL
    elif executed:
        scope = OrderStateScope.EXECUTED
    else:
        scope = OrderStateScope.OPEN
    orders = client.orders.list(portfolio, scope=scope, filters=filters)

    render(
        cli_ctx.output_format,
        orders.items,
        _ORDER_COLUMNS,
        title=f"Orders ({orders.total} total)",
        wide_columns=_ORDER_WIDE_COLUMNS,
        detail_renderer=_render_order_detail,
    )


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

    order = _find_order_paginated(client, portfolio, order_id)
    if order is None:
        raise NotFoundError(f"Order {order_id} not found")

    render(
        cli_ctx.output_format,
        order,
        _ORDER_COLUMNS,
        title=f"Order {order_id}",
        wide_columns=_ORDER_WIDE_COLUMNS,
        detail_renderer=_render_order_detail,
    )


def _find_order_paginated(
    client: SmartbrokerClient,
    portfolio: str,
    order_id: str,
) -> Optional[Order]:
    page_offset = 0
    while True:
        filters = OrderListFilters(
            order_direction=OrderDirectionFilter.ALL,
            page_offset=page_offset,
            page_size=_SEARCH_PAGE_SIZE,
        )
        orders = client.orders.list(
            portfolio, scope=OrderStateScope.ALL, filters=filters
        )
        for candidate in orders.items:
            if str(candidate.id) == order_id:
                return candidate
        fetched_so_far = page_offset + len(orders.items)
        if fetched_so_far >= orders.total:
            return None
        page_offset += _SEARCH_PAGE_SIZE
