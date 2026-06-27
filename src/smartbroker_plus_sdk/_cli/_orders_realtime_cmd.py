"""Realtime orders CLI subcommands."""

import logging
from typing import Optional

import typer
from rich.console import Console

_logger = logging.getLogger(__name__)

from smartbroker_plus_sdk._cli._client_factory import make_client
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._error_handler import cli_error_handler
from smartbroker_plus_sdk._cli._factory import make_group
from smartbroker_plus_sdk._cli._order_confirm import confirm_place
from smartbroker_plus_sdk._cli._order_views import ORDER_VIEW
from smartbroker_plus_sdk._cli._options import exchange_option, portfolio_option
from smartbroker_plus_sdk._cli._output import (
    ColumnDef,
    ListView,
    render_detail,
)
from smartbroker_plus_sdk._cli._payload_loader import extract_order_data, load_payload
from smartbroker_plus_sdk._cli._two_factor_resolver import resolve_two_factor_source
from smartbroker_plus_sdk._models._orders import (
    CalculatedRealtimeOrder,
    CalculationRealtimeResponse,
)
from smartbroker_plus_sdk.trading import (
    OrderDirection,
    OrderDirectionInput,
    OrderModel,
    RealtimeOrderRequest,
)

realtime_app = make_group(help="Realtime order commands.")

_EMPTY_MARKER = "-"


def _render_calculated_realtime_order_detail(
    response: CalculationRealtimeResponse,
) -> None:
    order = response.order_data
    console = Console()
    console.print("[bold]─── Identity ───[/bold]")
    console.print(f"  Request ID: {order.exante_request_id}")
    console.print(f"  Transaction Number: {order.transaction_number}")
    console.print(f"  ISIN: {order.isin}")
    console.print(f"  Exchange: {order.exchange}")
    console.print(f"  Direction: {order.transaction_direction.value}")
    console.print("[bold]─── Order params ───[/bold]")
    console.print(f"  Units: {order.numbers}")
    console.print(f"  Realtime Price: {order.realtime_price}")
    console.print(f"  Quotation: {order.quotation.value}")
    console.print("[bold]─── Fees & costs ───[/bold]")
    console.print(f"  Total Fee: {order.total_fee or _EMPTY_MARKER}")
    console.print(f"  Total Tax: {order.total_tax or _EMPTY_MARKER}")
    console.print(f"  Total Interest: {order.total_interest or _EMPTY_MARKER}")
    console.print(f"  Settle Amount: {order.settle_amount or _EMPTY_MARKER}")
    console.print(f"  Trade Amount: {order.trade_amount or _EMPTY_MARKER}")
    console.print(f"  Buying Power: {order.buying_power}")
    console.print(f"  Account Balance: {order.account_balance or _EMPTY_MARKER}")


CALCULATED_REALTIME_VIEW: ListView[CalculationRealtimeResponse] = ListView(
    title="Calculated Realtime Order",
    standard=(
        ColumnDef("ISIN", lambda row: row.order_data.isin),
        ColumnDef("Direction", lambda row: row.order_data.transaction_direction.value),
        ColumnDef("Units", lambda row: row.order_data.numbers),
        ColumnDef("Realtime Price", lambda row: row.order_data.realtime_price),
        ColumnDef("Buying Power", lambda row: row.order_data.buying_power),
    ),
    wide=(
        ColumnDef("Total Fee", lambda row: row.order_data.total_fee or _EMPTY_MARKER),
        ColumnDef("Total Tax", lambda row: row.order_data.total_tax or _EMPTY_MARKER),
        ColumnDef(
            "Settle Amount",
            lambda row: row.order_data.settle_amount or _EMPTY_MARKER,
        ),
        ColumnDef(
            "Account Balance",
            lambda row: row.order_data.account_balance or _EMPTY_MARKER,
        ),
        ColumnDef("Exchange", lambda row: row.order_data.exchange),
        ColumnDef("Trade Currency", lambda row: row.order_data.trade_currency),
    ),
    detail=_render_calculated_realtime_order_detail,
)

_CALCULATE_EPILOG = (
    "Model rules: QUOTE sends a realtime quote request. "
    "SELL direction typically requires --custody-country."
)


@realtime_app.command(name="calculate", epilog=_CALCULATE_EPILOG)
@cli_error_handler
def calculate_realtime_order(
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
    model: Optional[OrderModel] = typer.Option(
        None,
        "--model",
        case_sensitive=False,
        help="Order model. QUOTE sends a realtime quote request.",
    ),
    custody_country: Optional[str] = typer.Option(
        None,
        "--custody-country",
        help="Custody country (e.g. DE, DE_CRYPTO). Required for SELL.",
    ),
) -> None:
    """Preview a realtime order with live pricing."""
    cli_ctx: CliContext = ctx.obj
    client = make_client(cli_ctx)
    request = RealtimeOrderRequest(
        direction=OrderDirection(direction.value),
        isin=isin,
        exchange=exchange,
        units=units,
        model=model,
        custody_country=custody_country,
    )
    calculation = client.orders.calculate_realtime(portfolio, request)
    render_detail(cli_ctx, calculation, view=CALCULATED_REALTIME_VIEW)


@realtime_app.command(name="place")
@cli_error_handler
def place_realtime_order(
    ctx: typer.Context,
    portfolio: str = portfolio_option(),
    order_data_file: str = typer.Option(
        ..., "--order-data-file", help="Calc response JSON file (- for stdin)."
    ),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation prompt."),
    two_fa_token: Optional[str] = typer.Option(
        None, "--2fa-token", help="2FA token ID (bypasses cache lookup)."
    ),
    customer_id: Optional[str] = typer.Option(
        None, "--customer-id", help="Customer identifier."
    ),
) -> None:
    """Place a realtime order from a calculate response."""
    cli_ctx: CliContext = ctx.obj

    tfa_source = resolve_two_factor_source(cli_ctx, override=two_fa_token)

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

    client = make_client(cli_ctx, two_factor_source=tfa_source)
    calculated_order = CalculatedRealtimeOrder.model_validate(order_data)
    order = client.orders.place_realtime(portfolio, calculated_order, customer_id)
    render_detail(cli_ctx, order, view=ORDER_VIEW)
