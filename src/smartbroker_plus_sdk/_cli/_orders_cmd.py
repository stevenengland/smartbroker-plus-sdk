"""Orders CLI subcommands — list, get, calculate, and place."""

import logging
from dataclasses import dataclass
from typing import Optional

import typer
from rich.console import Console

_logger = logging.getLogger(__name__)

from smartbroker_plus_sdk._cli._client_factory import make_client
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._error_handler import cli_error_handler
from smartbroker_plus_sdk._cli._factory import make_group
from smartbroker_plus_sdk._cli._order_confirm import confirm_place
from smartbroker_plus_sdk._cli._output import (
    ColumnDef,
    ListView,
    render_detail,
    render_list,
)
from smartbroker_plus_sdk._cli._payload_loader import extract_order_data, load_payload
from smartbroker_plus_sdk._cli._two_factor_resolver import resolve_two_factor_source
from smartbroker_plus_sdk._exceptions import NotFoundError
from smartbroker_plus_sdk._models._orders import CalculatedOrder
from smartbroker_plus_sdk._models._paging import Paging
from smartbroker_plus_sdk.trading import (  # noqa: WPS235
    Order,
    OrderDirection,
    OrderDirectionFilter,
    OrderDirectionInput,
    OrderListFilters,
    OrderModel,
    OrderRequest,
    OrderStateScope,
    TrailingStopType,
    ValidityType,
)

orders_app = make_group(help="Order management commands.")

_EMPTY_MARKER = "-"
_PORTFOLIO_OPT = "--portfolio"
_PORTFOLIO_HELP = "Portfolio ID."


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


def _render_calculated_order_detail(order: CalculatedOrder) -> None:
    console = Console()
    console.print("[bold]─── Identity ───[/bold]")
    console.print(f"  ISIN: {order.isin}")
    console.print(f"  Security Identifier: {order.security_identifier}")
    console.print(f"  Depot Number: {order.depot_number}")
    console.print(f"  Account Number For Payment: {order.account_number_for_payment}")
    console.print(f"  Exchange: {order.exchange}")
    console.print(f"  Custody Country: {order.custody_country}")
    console.print("[bold]─── Order params ───[/bold]")
    console.print(f"  Type: {order.order_type.value}")
    console.print(f"  Direction: {order.transaction_direction.value}")
    console.print(f"  Units: {order.numbers}")
    console.print(f"  Validity: {order.validity.value}")
    console.print(f"  Limit: {_EMPTY_MARKER if order.limit is None else order.limit}")
    console.print(
        f"  Stop Limit: {_EMPTY_MARKER if order.stop_limit is None else order.stop_limit}"
    )
    console.print(
        f"  Trailing Stop: {_EMPTY_MARKER if order.trailing_stop is None else order.trailing_stop}"
    )
    console.print(
        f"  Trailing Stop Type: "
        f"{order.trailing_stop_type.value if order.trailing_stop_type else _EMPTY_MARKER}"
    )
    console.print(f"  Validity Timestamp: {order.validity_timestamp or _EMPTY_MARKER}")
    console.print("[bold]─── Fees & costs ───[/bold]")
    console.print(f"  Total Fee: {order.total_fee or _EMPTY_MARKER}")
    console.print(f"  Total Tax: {order.total_tax or _EMPTY_MARKER}")
    console.print(f"  Total Interest: {order.total_interest or _EMPTY_MARKER}")
    console.print(f"  Settle Amount: {order.settle_amount or _EMPTY_MARKER}")
    console.print(f"  Trade Amount: {order.trade_amount or _EMPTY_MARKER}")
    console.print(f"  Buying Power: {order.buying_power}")
    console.print(f"  Account Balance: {order.account_balance or _EMPTY_MARKER}")
    console.print(
        f"  Account Credit Limit: {order.account_credit_limit or _EMPTY_MARKER}"
    )


CALCULATED_ORDER_VIEW: ListView[CalculatedOrder] = ListView(
    title="Calculated Order",
    standard=(
        ColumnDef("ISIN", lambda row: row.isin),
        ColumnDef("Direction", lambda row: row.transaction_direction.value),
        ColumnDef("Units", lambda row: row.numbers),
        ColumnDef("Model", lambda row: row.order_type.value),
        ColumnDef("Last Price", lambda row: row.last_price or _EMPTY_MARKER),
    ),
    wide=(
        ColumnDef("Total Fee", lambda row: row.total_fee or _EMPTY_MARKER),
        ColumnDef("Total Tax", lambda row: row.total_tax or _EMPTY_MARKER),
        ColumnDef("Settle Amount", lambda row: row.settle_amount or _EMPTY_MARKER),
        ColumnDef("Buying Power", lambda row: row.buying_power),
        ColumnDef("Account Balance", lambda row: row.account_balance or _EMPTY_MARKER),
    ),
    detail=_render_calculated_order_detail,
)

from smartbroker_plus_sdk._cli._orders_modification_cmd import orders_modification_app

orders_app.add_typer(orders_modification_app, name="modification")

from smartbroker_plus_sdk._cli._orders_realtime_cmd import realtime_app

orders_app.add_typer(realtime_app, name="realtime")


@dataclass
class _CancelledOrder:
    order_id: str


def _render_cancelled_order_detail(record: _CancelledOrder) -> None:
    console = Console()
    console.print(f"[bold]Cancelled order:[/bold] {record.order_id}")


_CANCEL_VIEW: ListView[_CancelledOrder] = ListView(
    title="Cancelled Order",
    standard=(ColumnDef("Order ID", lambda row: row.order_id),),
    wide=(),
    detail=_render_cancelled_order_detail,
)


@orders_app.command(name="list")
@cli_error_handler
def list_orders(
    ctx: typer.Context,
    portfolio: str = typer.Option(..., _PORTFOLIO_OPT, help=_PORTFOLIO_HELP),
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
    page_offset: int = typer.Option(
        1, "--page-offset", help="Pagination offset (1-based)."
    ),
    page_size: int = typer.Option(20, "--page-size", help="Page size."),
) -> None:
    """List orders for a portfolio."""
    cli_ctx: CliContext = ctx.obj
    client = make_client(cli_ctx)
    filters = OrderListFilters(
        order_direction=OrderDirectionFilter.ALL,
        isin=isin,
        exchange=exchange,
        paging=Paging(page_offset=page_offset, page_size=page_size),
    )
    orders = client.orders.list(portfolio, scope=state, filters=filters)
    render_list(cli_ctx, orders.items, total=orders.total, view=ORDER_VIEW)


@orders_app.command(name="get")
@cli_error_handler
def show_order(
    ctx: typer.Context,
    order_id: str = typer.Argument(help="The order ID."),
    portfolio: str = typer.Option(..., _PORTFOLIO_OPT, help=_PORTFOLIO_HELP),
) -> None:
    """Get a single order by ID."""
    cli_ctx: CliContext = ctx.obj
    client = make_client(cli_ctx)
    order = client.orders.find_by_id(portfolio, order_id)
    if order is None:
        raise NotFoundError(f"Order {order_id} not found")
    render_detail(cli_ctx, order, view=ORDER_VIEW)


_CALCULATE_EPILOG = (
    "Model rules: LIMIT requires --limit; STOP_LIMIT requires --stop-limit; "
    "TRAILING_STOP_LOSS requires --trailing-stop and --trailing-stop-type. "
    "Validity rules: GOOD_FOR_DATE requires --validity-date-time."
)


@orders_app.command(name="calculate", epilog=_CALCULATE_EPILOG)
@cli_error_handler
def calculate_order(
    ctx: typer.Context,
    portfolio: str = typer.Option(..., _PORTFOLIO_OPT, help=_PORTFOLIO_HELP),
    isin: str = typer.Option(..., "--isin", help="Instrument ISIN."),
    exchange: str = typer.Option(..., "--exchange", help="Exchange short code."),
    direction: OrderDirectionInput = typer.Option(
        ...,
        "--direction",
        case_sensitive=False,
        help="Direction: buy or sell.",
    ),
    units: float = typer.Option(..., "--units", help="Number of units."),
    model: OrderModel = typer.Option(
        OrderModel.MARKET,
        "--model",
        case_sensitive=False,
        help="Order model (MARKET, LIMIT, …).",
    ),
    validity_type: ValidityType = typer.Option(
        ValidityType.GOOD_FOR_THE_DAY,
        "--validity-type",
        case_sensitive=False,
        help="Order validity type.",
    ),
    limit: Optional[float] = typer.Option(None, "--limit", help="Limit price."),
    stop_limit: Optional[float] = typer.Option(
        None, "--stop-limit", help="Stop-limit price."
    ),
    trailing_stop: Optional[float] = typer.Option(
        None,
        "--trailing-stop",
        help="Trailing distance. Required when --model=TRAILING_STOP_LOSS.",
    ),
    trailing_stop_type: Optional[TrailingStopType] = typer.Option(
        None,
        "--trailing-stop-type",
        case_sensitive=False,
        help="ABSOLUTE or PERCENTAGE. Required when --model=TRAILING_STOP_LOSS.",
    ),
    validity_date_time: Optional[str] = typer.Option(
        None,
        "--validity-date-time",
        help="Expiry timestamp (ISO 8601). Required when --validity-type=GOOD_FOR_DATE.",
    ),
    custody_country: Optional[str] = typer.Option(
        None,
        "--custody-country",
        help="Custody country (e.g. DE, DE_CRYPTO). Required for SELL.",
    ),
    account_number: Optional[str] = typer.Option(
        None,
        "--account-number",
        help="Crypto account number. Pairs with --custody-country=DE_CRYPTO.",
    ),
) -> None:
    """Preview order fees and buying power before placing."""
    cli_ctx: CliContext = ctx.obj
    client = make_client(cli_ctx)
    request = OrderRequest(
        direction=OrderDirection(direction.value),
        isin=isin,
        exchange=exchange,
        model=model,
        units=units,
        validity_type=validity_type,
        limit=limit,
        stop_limit=stop_limit,
        trailing_stop=trailing_stop,
        trailing_stop_type=trailing_stop_type,
        validity_date_time=validity_date_time,
        custody_country=custody_country,
        account_number=account_number,
    )
    calculation = client.orders.calculate(portfolio, request).order_data
    render_detail(cli_ctx, calculation, view=CALCULATED_ORDER_VIEW)


@orders_app.command(name="place")
@cli_error_handler
def place_order(
    ctx: typer.Context,
    portfolio: str = typer.Option(..., _PORTFOLIO_OPT, help=_PORTFOLIO_HELP),
    order_data_file: str = typer.Option(
        ..., "--order-data-file", help="Calc response JSON file (- for stdin)."
    ),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation prompt."),
    two_fa_token: Optional[str] = typer.Option(
        None, "--2fa-token", help="2FA token ID (bypasses cache lookup)."
    ),
) -> None:
    """Place a basic order from a calculate response."""
    cli_ctx: CliContext = ctx.obj

    tfa_source = resolve_two_factor_source(cli_ctx, override=two_fa_token)

    payload = load_payload(order_data_file)
    order_data = extract_order_data(payload)

    if not confirm_place(order_data, auto_yes=yes):
        _logger.info("user aborted placement")
        typer.echo("aborted by user")
        raise typer.Exit(0)

    client = make_client(cli_ctx, two_factor_source=tfa_source)
    calculated_order = CalculatedOrder.model_validate(order_data)
    order = client.orders.place(portfolio, calculated_order)
    render_detail(cli_ctx, order, view=ORDER_VIEW)


@orders_app.command(name="cancel")
@cli_error_handler
def cancel_order(
    ctx: typer.Context,
    order_id: str = typer.Argument(help="Order ID to cancel."),
    portfolio: str = typer.Option(..., _PORTFOLIO_OPT, help=_PORTFOLIO_HELP),
    two_fa_token: Optional[str] = typer.Option(
        None, "--2fa-token", help="2FA token ID (bypasses cache lookup)."
    ),
) -> None:
    """Cancel an open order using a cached APPROVED 2FA token."""
    cli_ctx: CliContext = ctx.obj
    tfa_source = resolve_two_factor_source(cli_ctx, override=two_fa_token)
    client = make_client(cli_ctx, two_factor_source=tfa_source)
    client.orders.cancel(portfolio, order_id)
    render_detail(cli_ctx, _CancelledOrder(order_id=order_id), _CANCEL_VIEW)
