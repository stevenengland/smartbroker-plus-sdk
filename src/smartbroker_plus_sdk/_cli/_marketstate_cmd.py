"""Marketstate CLI subcommand — query live crypto prices."""

import typer
from rich.console import Console

from smartbroker_plus_sdk._cli._client_factory import make_client
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._error_handler import cli_error_handler
from smartbroker_plus_sdk._cli._factory import make_group
from smartbroker_plus_sdk._cli._output import ColumnDef, ListView, render_detail
from smartbroker_plus_sdk._models._marketstate import Marketstate

marketstate_app = make_group(help="Marketstate commands.")

_EMPTY_MARKER = "-"


def _bid_value(row: Marketstate) -> str:
    if row.bid is None or row.bid.value is None:
        return ""
    return str(row.bid.value)


def _ask_value(row: Marketstate) -> str:
    if row.ask is None or row.ask.value is None:
        return ""
    return str(row.ask.value)


def _bid_quantity(row: Marketstate) -> str:
    if row.bid is None or row.bid.quantity is None:
        return ""
    return str(row.bid.quantity)


def _ask_quantity(row: Marketstate) -> str:
    if row.ask is None or row.ask.quantity is None:
        return ""
    return str(row.ask.quantity)


def _bid_datetime(row: Marketstate) -> str:
    if row.bid is None or row.bid.datetime is None:
        return ""
    return str(row.bid.datetime)


def _ask_datetime(row: Marketstate) -> str:
    if row.ask is None or row.ask.datetime is None:
        return ""
    return str(row.ask.datetime)


def _render_marketstate_detail(row: Marketstate) -> None:
    console = Console()
    console.print("[bold]─── Instrument ───[/bold]")
    console.print(f"  ISIN: {row.isin or _EMPTY_MARKER}")
    console.print(f"  Currency: {row.currency or _EMPTY_MARKER}")
    console.print(f"  Quality: {row.quality or _EMPTY_MARKER}")
    console.print("[bold]─── Bid ───[/bold]")
    console.print(f"  Value: {_bid_value(row) or _EMPTY_MARKER}")
    console.print(f"  Quantity: {_bid_quantity(row) or _EMPTY_MARKER}")
    console.print(f"  Datetime: {_bid_datetime(row) or _EMPTY_MARKER}")
    console.print("[bold]─── Ask ───[/bold]")
    console.print(f"  Value: {_ask_value(row) or _EMPTY_MARKER}")
    console.print(f"  Quantity: {_ask_quantity(row) or _EMPTY_MARKER}")
    console.print(f"  Datetime: {_ask_datetime(row) or _EMPTY_MARKER}")


_MARKETSTATE_VIEW: ListView[Marketstate] = ListView(
    title="Crypto Prices",
    standard=(
        ColumnDef("ISIN", lambda row: row.isin or ""),
        ColumnDef("Currency", lambda row: row.currency or ""),
        ColumnDef("Bid", _bid_value),
        ColumnDef("Ask", _ask_value),
    ),
    wide=(
        ColumnDef("Bid Quantity", _bid_quantity),
        ColumnDef("Ask Quantity", _ask_quantity),
        ColumnDef("Bid Datetime", _bid_datetime),
        ColumnDef("Ask Datetime", _ask_datetime),
        ColumnDef("Quality", lambda row: row.quality or ""),
    ),
    detail=_render_marketstate_detail,
)


@marketstate_app.command(name="crypto-prices")
@cli_error_handler
def fetch_crypto_prices(ctx: typer.Context, isin: str = typer.Argument(...)) -> None:
    """Fetch live crypto pricing data for an instrument by ISIN.

    The endpoint serves the Baader crypto feed only. A securities ISIN
    answers with an unhandled server error, not an empty result.
    """
    cli_ctx: CliContext = ctx.obj
    client = make_client(cli_ctx)
    record = client.marketstate.get_crypto_prices(isin)
    render_detail(cli_ctx, record, view=_MARKETSTATE_VIEW)
