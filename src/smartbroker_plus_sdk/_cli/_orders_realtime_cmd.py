"""Realtime orders CLI subcommands."""

from typing import Optional

import typer

from smartbroker_plus_sdk._cli._client_factory import make_client
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._error_handler import cli_error_handler
from smartbroker_plus_sdk._cli._factory import make_group
from smartbroker_plus_sdk._cli._output import render_json
from smartbroker_plus_sdk._models._common import OrderDirectionInput, OrderModel
from smartbroker_plus_sdk.trading import OrderDirection, RealtimeOrderRequest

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
        help="Order model (e.g. QUOTE).",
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
