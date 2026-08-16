"""Shared CLI views for ``Order`` rendered across multiple command modules.

`Order` is the response type of `orders place`, `orders realtime place`, and
`orders modification modify`. The view lives here — not in `_orders_cmd.py` —
so the modification and realtime command modules can import it without
forming a circular dependency with `_orders_cmd.py` (which in turn registers
their sub-apps via `add_typer`).
"""

from rich.console import Console

from smartbroker_plus_sdk._cli._output import ColumnDef, ListView
from smartbroker_plus_sdk.trading import Order

_EMPTY_MARKER = "-"


def _render_order_detail(order: Order) -> None:
    console = Console()
    status = order.status.value if order.status else _EMPTY_MARKER
    instrument = order.instrument_type.value if order.instrument_type else _EMPTY_MARKER
    console.print("[bold]─── Identity ───[/bold]")
    console.print(f"  ID: {order.id}")
    console.print(f"  Number: {order.number}")
    console.print(f"  Status: {status}")
    console.print("[bold]─── Instrument ───[/bold]")
    console.print(f"  ISIN: {order.isin}")
    console.print(f"  Name: {order.asset_name}")
    console.print(f"  Type: {instrument}")
    console.print("[bold]─── Pricing ───[/bold]")
    console.print(f"  Direction: {order.direction.value}")
    console.print(f"  Model: {order.model.value}")
    console.print(f"  Units: {order.units}")
    console.print(f"  Limit: {order.limit or _EMPTY_MARKER}")
    console.print(f"  Stop Limit: {order.stop_limit or _EMPTY_MARKER}")
    validity = order.validity_type.value if order.validity_type else _EMPTY_MARKER
    console.print("[bold]─── Validity ───[/bold]")
    console.print(f"  Type: {validity}")
    console.print(f"  DateTime: {order.validity_date_time or _EMPTY_MARKER}")
    console.print("[bold]─── Fees ───[/bold]")
    console.print(f"  Fee: {order.fee or _EMPTY_MARKER}")


ORDER_VIEW: ListView[Order] = ListView(
    title="Orders",
    standard=(
        ColumnDef("ID", lambda row: row.id),
        ColumnDef("Number", lambda row: row.number),
        ColumnDef("ISIN", lambda row: row.isin),
        ColumnDef("Name", lambda row: row.asset_name),
        ColumnDef("Direction", lambda row: row.direction.value),
        ColumnDef("Units", lambda row: row.units),
        ColumnDef("Model", lambda row: row.model.value),
        ColumnDef(
            "Status",
            lambda row: row.status.value if row.status else _EMPTY_MARKER,
        ),
    ),
    wide=(
        ColumnDef("Exchange", lambda row: row.exchange or _EMPTY_MARKER),
        ColumnDef("Limit", lambda row: row.limit or _EMPTY_MARKER),
        ColumnDef("Created", lambda row: row.creation_date_time),
        ColumnDef("Currency", lambda row: row.trade_currency),
        ColumnDef(
            "Asset Short Code", lambda row: row.asset_short_code or _EMPTY_MARKER
        ),
        ColumnDef("Execution Price", lambda row: row.execution_price or _EMPTY_MARKER),
        ColumnDef(
            "Execution Datetime", lambda row: row.execution_date_time or _EMPTY_MARKER
        ),
        ColumnDef("Fee", lambda row: row.fee or _EMPTY_MARKER),
        ColumnDef(
            "Validity Datetime", lambda row: row.validity_date_time or _EMPTY_MARKER
        ),
        ColumnDef(
            "Status Detail",
            lambda row: row.status_detail.value if row.status_detail else _EMPTY_MARKER,
        ),
    ),
    detail=_render_order_detail,
)
