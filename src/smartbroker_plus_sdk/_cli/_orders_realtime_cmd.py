"""Realtime orders CLI subcommands."""

from typing import Optional

import typer

from smartbroker_plus_sdk._cli._client_factory import make_client
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._error_handler import cli_error_handler
from smartbroker_plus_sdk._cli._factory import make_group
from smartbroker_plus_sdk._cli._not_configured_error import NotConfiguredError
from smartbroker_plus_sdk._cli._order_confirm import confirm_place
from smartbroker_plus_sdk._cli._output import render_json
from smartbroker_plus_sdk._cli._payload_loader import load_payload
from smartbroker_plus_sdk._cli._two_factor_resolver import resolve_two_factor_source
from smartbroker_plus_sdk._models._orders import CalculatedRealtimeOrder
from smartbroker_plus_sdk.trading import (
    OrderDirection,
    OrderDirectionInput,
    OrderModel,
    RealtimeOrderRequest,
)

_MALFORMED_PAYLOAD_MSG = (
    "Payload missing 'orderData' key; pass the full calculate response."
)

realtime_app = make_group(help="Realtime order commands.")

_CALCULATE_EPILOG = (
    "Model rules: QUOTE sends a realtime quote request. "
    "SELL direction typically requires --custody-country."
)


@realtime_app.command(name="calculate", epilog=_CALCULATE_EPILOG)
@cli_error_handler
def calculate_realtime_order(
    ctx: typer.Context,
    portfolio: str = typer.Option(..., "--portfolio", help="Portfolio ID."),
    isin: str = typer.Option(..., "--isin", help="Instrument ISIN."),
    exchange: str = typer.Option(..., "--exchange", help="Exchange short code."),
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
    render_json(calculation)


@realtime_app.command(name="place")
@cli_error_handler
def place_realtime_order(
    ctx: typer.Context,
    portfolio: str = typer.Option(..., "--portfolio", help="Portfolio ID."),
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
    order_data = payload.get("orderData")
    if not isinstance(order_data, dict):
        raise NotConfiguredError(_MALFORMED_PAYLOAD_MSG)

    if not confirm_place(order_data, auto_yes=yes):
        typer.echo("aborted by user")
        raise typer.Exit(0)

    client = make_client(cli_ctx, two_factor_source=tfa_source)
    calculated_order = CalculatedRealtimeOrder.model_validate(order_data)
    order = client.orders.place_realtime(portfolio, calculated_order, customer_id)
    render_json(order)
