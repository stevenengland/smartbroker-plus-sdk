"""Orders CLI subcommands — list, get, calculate, and place."""

import logging
from datetime import date, datetime
from typing import Optional

import typer
from pydantic import BaseModel, ConfigDict
from rich.console import Console

_logger = logging.getLogger(__name__)

from smartbroker_plus_sdk._cli._client_factory import make_client
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._error_handler import cli_error_handler
from smartbroker_plus_sdk._cli._factory import make_group
from smartbroker_plus_sdk._cli._order_confirm import confirm_place
from smartbroker_plus_sdk._cli._order_views import ORDER_VIEW
from smartbroker_plus_sdk._cli._orders_modification_cmd import orders_modification_app
from smartbroker_plus_sdk._cli._orders_realtime_cmd import realtime_app
from smartbroker_plus_sdk._cli._options import (
    account_option,
    exchange_option,
    page_offset_option,
    page_size_option,
    portfolio_option,
)
from smartbroker_plus_sdk._cli._orders_search_query import parse_search_query
from smartbroker_plus_sdk._cli._output import (
    ColumnDef,
    ListView,
    render_detail,
    render_list,
)
from smartbroker_plus_sdk._cli._payload_loader import extract_order_data, load_payload
from smartbroker_plus_sdk._exceptions import NotFoundError, base_arguments_of
from smartbroker_plus_sdk.trading import (  # noqa: WPS235
    CalculatedOrder,
    CalculationResponse,
    OrderDirection,
    OrderDirectionFilter,
    OrderDirectionInput,
    OrderListFilters,
    OrderModel,
    OrderRequest,
    Orders,
    OrderState,
    OrderStateScope,
    OrdersV2,
    Paging,
    SortDirection,
    TrailingStopType,
    ValidityType,
)

_ISO_DATE_HELP = "ISO date (YYYY-MM-DD)."

orders_app = make_group(help="Order management commands.")


def _as_date(moment: Optional[datetime]) -> Optional[date]:
    if moment is None:
        return None
    return moment.date()


_EMPTY_MARKER = "-"


def _render_calculated_order_detail(response: CalculationResponse) -> None:
    order = response.order_data
    console = Console()
    console.print("[bold]─── Identity ───[/bold]")
    console.print(f"  Request ID: {order.exante_request_id}")
    console.print(f"  ISIN: {order.isin}")
    console.print(f"  Exchange: {order.exchange}")
    console.print(f"  Direction: {order.transaction_direction.value}")
    console.print("[bold]─── Order params ───[/bold]")
    console.print(f"  Model: {order.order_type.value}")
    console.print(f"  Units: {order.numbers}")
    console.print(f"  Limit: {_EMPTY_MARKER if order.limit is None else order.limit}")
    console.print(
        f"  Stop Limit: {_EMPTY_MARKER if order.stop_limit is None else order.stop_limit}"
    )
    console.print(f"  Validity Type: {order.validity.value}")
    console.print(f"  Validity Date Time: {order.validity_timestamp or _EMPTY_MARKER}")
    console.print("[bold]─── Fees & costs ───[/bold]")
    console.print(f"  Total Fee: {order.total_fee or _EMPTY_MARKER}")
    console.print(f"  Total Tax: {order.total_tax or _EMPTY_MARKER}")
    console.print(f"  Total Interest: {order.total_interest or _EMPTY_MARKER}")
    console.print(f"  Settle Amount: {order.settle_amount or _EMPTY_MARKER}")
    console.print(f"  Trade Amount: {order.trade_amount or _EMPTY_MARKER}")
    console.print(f"  Buying Power: {order.buying_power}")
    console.print(f"  Account Balance: {order.account_balance or _EMPTY_MARKER}")


CALCULATED_ORDER_VIEW: ListView[CalculationResponse] = ListView(
    title="Calculated Order",
    standard=(
        ColumnDef("ISIN", lambda row: row.order_data.isin),
        ColumnDef("Direction", lambda row: row.order_data.transaction_direction.value),
        ColumnDef("Units", lambda row: row.order_data.numbers),
        ColumnDef("Model", lambda row: row.order_data.order_type.value),
        ColumnDef("Last Price", lambda row: row.order_data.last_price or _EMPTY_MARKER),
    ),
    wide=(
        ColumnDef("Total Fee", lambda row: row.order_data.total_fee or _EMPTY_MARKER),
        ColumnDef("Total Tax", lambda row: row.order_data.total_tax or _EMPTY_MARKER),
        ColumnDef(
            "Settle Amount", lambda row: row.order_data.settle_amount or _EMPTY_MARKER
        ),
        ColumnDef("Buying Power", lambda row: row.order_data.buying_power),
        ColumnDef(
            "Account Balance",
            lambda row: row.order_data.account_balance or _EMPTY_MARKER,
        ),
    ),
    detail=_render_calculated_order_detail,
)


orders_app.add_typer(orders_modification_app, name="modification")
orders_app.add_typer(realtime_app, name="realtime")


class _CancelledOrder(BaseModel):
    model_config = ConfigDict(extra="forbid")

    number: str


def _render_cancelled_order_detail(record: _CancelledOrder) -> None:
    console = Console()
    console.print(f"[bold]Cancelled order:[/bold] {record.number}")


_CANCEL_VIEW: ListView[_CancelledOrder] = ListView(
    title="Cancelled Order",
    standard=(ColumnDef("Order number", lambda row: row.number),),
    wide=(),
    detail=_render_cancelled_order_detail,
)


@orders_app.command(name="list")
@cli_error_handler
def list_orders(  # noqa: WPS211
    ctx: typer.Context,
    portfolio: str = portfolio_option(),
    state: OrderStateScope = typer.Option(
        OrderStateScope.OPEN,
        "--state",
        case_sensitive=False,
        help="Path scope: open, executed, or all.",
    ),
    direction: OrderDirectionFilter = typer.Option(
        OrderDirectionFilter.ALL,
        "--direction",
        case_sensitive=False,
        help="Filter by direction: buy, sell, or all.",
    ),
    order_states: Optional[list[OrderState]] = typer.Option(
        None,
        "--order-states",
        case_sensitive=False,
        help="Query-level state filter (repeatable): open, executed, cancelled.",
    ),
    number: Optional[str] = typer.Option(
        None, "--number", help="Filter by order number."
    ),
    isin: Optional[str] = typer.Option(None, "--isin", help="Filter by ISIN."),
    exchange: Optional[str] = exchange_option(default=None, help="Filter by exchange."),
    from_date: Optional[datetime] = typer.Option(
        None,
        "--from",
        formats=["%Y-%m-%d"],
        help=f"Earliest order date. {_ISO_DATE_HELP}",
    ),
    to_date: Optional[datetime] = typer.Option(
        None, "--to", formats=["%Y-%m-%d"], help=f"Latest order date. {_ISO_DATE_HELP}"
    ),
    sort_direction: Optional[SortDirection] = typer.Option(
        None,
        "--sort-direction",
        case_sensitive=False,
        help="Sort direction: asc or desc.",
    ),
    sort_columns: Optional[list[str]] = typer.Option(
        None, "--sort-columns", help="Column(s) to sort by (repeatable)."
    ),
    page_offset: int = page_offset_option(),
    page_size: int = page_size_option(),
    account_number: Optional[str] = account_option(
        help="List a specific securities account's orders (V2 account scope).",
    ),
    with_partial_executions: bool = typer.Option(
        False,
        "--with-partial-executions",
        help="Request the richer V2 listing with partial-execution summaries.",
        rich_help_panel="V2 listing",
    ),
) -> None:
    """List orders for a portfolio."""
    cli_ctx: CliContext = ctx.obj
    client = make_client(cli_ctx)
    filters = OrderListFilters(
        order_direction=direction,
        order_states=order_states or None,
        number=number,
        isin=isin,
        exchange=exchange,
        from_date=_as_date(from_date),
        to_date=_as_date(to_date),
        paging=Paging(page_offset=page_offset, page_size=page_size),
        sort_direction=sort_direction,
        sort_columns=sort_columns or None,
    )
    if with_partial_executions:
        orders: Orders | OrdersV2 = client.orders.list(
            portfolio,
            scope=state,
            filters=filters,
            account_number=account_number,
            include_partial_executions=True,
        )
    else:
        orders = client.orders.list(
            portfolio,
            scope=state,
            filters=filters,
            account_number=account_number,
        )
    render_list(cli_ctx, orders.items, total=orders.total, view=ORDER_VIEW)


def _reworded_not_found(source: NotFoundError, message: str) -> NotFoundError:
    """Say which order was not found, keeping the response facts for ``-v``.

    ``problem_detail`` is the one base argument left behind, on purpose: the
    error handler would print its message key and violations even without
    ``-v``. Its ``detail`` goes with it, so ``-v`` does not show that either.
    """
    base_arguments = base_arguments_of(source)
    base_arguments["problem_detail"] = None
    return NotFoundError(message, **base_arguments)


@orders_app.command(name="get")
@cli_error_handler
def show_order(
    ctx: typer.Context,
    order_number: str = typer.Argument(help="The order number."),
    portfolio: str = portfolio_option(),
) -> None:
    """Get a single order by number."""
    cli_ctx: CliContext = ctx.obj
    client = make_client(cli_ctx)
    try:
        retrieved = client.orders.get(portfolio, order_number)
    except NotFoundError as exc:
        raise _reworded_not_found(exc, f"No order with number {order_number} found.")
    if not retrieved.items:
        raise NotFoundError(f"No order with number {order_number} found.")
    render_detail(cli_ctx, retrieved.items[0], view=ORDER_VIEW)


@orders_app.command(name="get-by-id")
@cli_error_handler
def show_order_by_internal_id(
    ctx: typer.Context,
    internal_id: int = typer.Argument(
        help="The order's internal id — Order.id, not the order number."
    ),
    portfolio: str = portfolio_option(),
) -> None:
    """Get a single order by its internal id."""
    cli_ctx: CliContext = ctx.obj
    client = make_client(cli_ctx)
    try:
        retrieved = client.orders.get_by_internal_id(portfolio, internal_id)
    except NotFoundError as exc:
        raise _reworded_not_found(
            exc, f"No order with internal id {internal_id} found."
        )
    render_detail(cli_ctx, retrieved, view=ORDER_VIEW)


_SEARCH_EPILOG = (
    "Tokens are key<op>value, combined with AND. Operators: = (equality), "
    "~ (case-insensitive substring), >= / <= (bounded range). "
    "Keys: id, number, isin, asset_name, exchange, status, direction, "
    "model, units, creation_date_time."
)


@orders_app.command(name="search", epilog=_SEARCH_EPILOG)
@cli_error_handler
def search_orders(
    ctx: typer.Context,
    tokens: list[str] = typer.Argument(
        ..., metavar="KEY<OP>VALUE...", help="Search tokens, combined with AND."
    ),
    portfolio: str = portfolio_option(),
) -> None:
    """Search orders by any field using key<op>value tokens."""
    cli_ctx: CliContext = ctx.obj
    plan = parse_search_query(tokens)
    client = make_client(cli_ctx)
    fetched = client.orders.iter_all(
        portfolio, scope=OrderStateScope.ALL, filters=plan.server_filters
    )
    matches = [
        order
        for order in fetched
        if all(predicate(order) for predicate in plan.predicates)
    ]
    render_list(cli_ctx, matches, total=len(matches), view=ORDER_VIEW)


_CALCULATE_EPILOG = (
    "Model rules: LIMIT requires --limit; STOP_LIMIT requires --stop-limit; "
    "TRAILING_STOP_LOSS requires --trailing-stop and --trailing-stop-type. "
    "Validity rules: GOOD_FOR_DATE requires --validity-date-time. "
    "SELL direction requires --custody-country."
)


@orders_app.command(name="calculate", epilog=_CALCULATE_EPILOG)
@cli_error_handler
def calculate_order(
    ctx: typer.Context,
    portfolio: str = portfolio_option(),
    isin: str = typer.Option(..., "--isin", help="Instrument ISIN."),
    exchange: str = exchange_option(),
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
    calculation = client.orders.calculate(portfolio, request)
    render_detail(cli_ctx, calculation, view=CALCULATED_ORDER_VIEW)


@orders_app.command(name="place")
@cli_error_handler
def place_order(
    ctx: typer.Context,
    portfolio: str = portfolio_option(),
    order_data_file: str = typer.Option(
        ..., "--order-data-file", help="Calc response JSON file (- for stdin)."
    ),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation prompt."),
) -> None:
    """Place a basic order from a calculate response."""
    cli_ctx: CliContext = ctx.obj

    payload = load_payload(order_data_file)
    order_data = extract_order_data(payload)

    portfolio_source = ctx.get_parameter_source("portfolio")
    portfolio_from_env = (
        portfolio_source is not None and portfolio_source.name == "ENVIRONMENT"
    )

    if not confirm_place(
        order_data,
        auto_yes=yes,
        portfolio=portfolio,
        portfolio_from_env=portfolio_from_env,
    ):
        _logger.info("user aborted placement")
        typer.echo("aborted by user")
        raise typer.Exit(0)

    client = make_client(cli_ctx)
    calculated_order = CalculatedOrder.model_validate(order_data)
    order = client.orders.place(portfolio, calculated_order)
    render_detail(cli_ctx, order, view=ORDER_VIEW)


@orders_app.command(name="cancel")
@cli_error_handler
def cancel_order(
    ctx: typer.Context,
    order_number: str = typer.Argument(help="Order number to cancel."),
    portfolio: str = portfolio_option(),
) -> None:
    """Cancel an open order."""
    cli_ctx: CliContext = ctx.obj
    client = make_client(cli_ctx)
    client.orders.cancel(portfolio, order_number)
    render_detail(cli_ctx, _CancelledOrder(number=order_number), view=_CANCEL_VIEW)
