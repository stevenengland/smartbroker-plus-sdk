"""Modifications CLI subcommands — properties, history, calculate, modify."""

from typing import Optional

import typer
from rich.console import Console

from smartbroker_plus_api._cli._client_factory import make_client
from smartbroker_plus_api._cli._context import CliContext
from smartbroker_plus_api._cli._detail_renderers import register_detail_renderer
from smartbroker_plus_api._cli._error_handler import cli_error_handler
from smartbroker_plus_api._cli._output import (
    ColumnDef,
    print_info,
    print_success,
    render,
)
from smartbroker_plus_api._cli._payload_loader import require_payload
from smartbroker_plus_api._models._modifications import (
    ModificationCalculationRequest,
    ModificationHistoryEntry,
    ModificationProperties,
    ModificationRequest,
)

modifications_app = typer.Typer(help="Order modification commands.")

_EMPTY_MARKER = "-"
_PORTFOLIO_HELP = "Portfolio ID."
_ORDER_HELP = "Order number."
_PAYLOAD_HELP = "JSON payload file path."

_PROPS_COLUMNS = (
    ColumnDef("OrderID", lambda row: row.order_data.id),
    ColumnDef("Modifiable", lambda row: row.order_data.is_modifiable),
)

_PROPS_WIDE_COLUMNS = (
    ColumnDef("CanChangeLimit", lambda row: row.capabilities.can_change_limit),
    ColumnDef(
        "CanChangeStopLimit",
        lambda row: row.capabilities.can_change_stop_limit,
    ),
    ColumnDef("CanChangeModel", lambda row: row.capabilities.can_change_model),
)

_HISTORY_COLUMNS = (
    ColumnDef("ID", lambda row: row.id or _EMPTY_MARKER),
    ColumnDef(
        "Status",
        lambda row: row.status.value if row.status else _EMPTY_MARKER,
    ),
    ColumnDef("Created", lambda row: row.created_on or _EMPTY_MARKER),
)

_HISTORY_WIDE_COLUMNS = (
    ColumnDef("Modified", lambda row: row.modified_on or _EMPTY_MARKER),
    ColumnDef("RequestNumber", lambda row: row.request_number or _EMPTY_MARKER),
)

_CALC_COLUMNS = (
    ColumnDef(
        "ExanteID",
        lambda row: row.modification_values.exante_request_id or _EMPTY_MARKER,
    ),
    ColumnDef(
        "Model",
        lambda row: (
            row.modification_values.model.value
            if row.modification_values.model
            else _EMPTY_MARKER
        ),
    ),
    ColumnDef(
        "Limit",
        lambda row: row.modification_values.limit or _EMPTY_MARKER,
    ),
)


def _render_props_detail(props: ModificationProperties) -> None:
    console = Console()
    console.print(f"[bold]Order ID:[/bold] {props.order_data.id}")
    console.print(f"[bold]Modifiable:[/bold] {props.order_data.is_modifiable}")
    console.print("[bold]─── Capabilities ───[/bold]")
    caps = props.capabilities
    console.print(f"  CanChangeModel: {caps.can_change_model}")
    console.print(f"  CanChangeLimit: {caps.can_change_limit}")
    console.print(f"  CanChangeStopLimit: {caps.can_change_stop_limit}")
    console.print(f"  CanChangeTrailingStop: {caps.can_change_trailing_stop}")
    console.print(f"  CanChangeValidity: {caps.can_change_validity_date_time}")


def _render_history_detail(entry: ModificationHistoryEntry) -> None:
    console = Console()
    console.print(f"[bold]ID:[/bold] {entry.id}")
    console.print(
        f"[bold]Status:[/bold] "
        f"{entry.status.value if entry.status else _EMPTY_MARKER}"
    )
    console.print(f"[bold]Created:[/bold] {entry.created_on or _EMPTY_MARKER}")
    console.print(f"[bold]Modified:[/bold] {entry.modified_on or _EMPTY_MARKER}")


register_detail_renderer(ModificationProperties, _render_props_detail)
register_detail_renderer(ModificationHistoryEntry, _render_history_detail)


@modifications_app.command(name="properties")
@cli_error_handler
def show_properties(
    ctx: typer.Context,
    portfolio_id: str = typer.Argument(help=_PORTFOLIO_HELP),
    order_id: str = typer.Argument(help=_ORDER_HELP),
) -> None:
    """Get modification properties for an order."""
    cli_ctx: CliContext = ctx.obj
    client = make_client(cli_ctx)
    props = client.order_modifications.get_modification_properties(
        portfolio_id, order_id
    )
    render(
        cli_ctx.output_format,
        props,
        _PROPS_COLUMNS,
        title=f"Modification Properties: {order_id}",
        wide_columns=_PROPS_WIDE_COLUMNS,
        detail_renderer=_render_props_detail,
    )


@modifications_app.command(name="history")
@cli_error_handler
def show_history(
    ctx: typer.Context,
    portfolio_id: str = typer.Argument(help=_PORTFOLIO_HELP),
    order_id: str = typer.Argument(help=_ORDER_HELP),
) -> None:
    """Get modification history for an order."""
    cli_ctx: CliContext = ctx.obj
    client = make_client(cli_ctx)
    history = client.order_modifications.get_modification_history(
        portfolio_id, order_id
    )
    render(
        cli_ctx.output_format,
        history.modification_history,
        _HISTORY_COLUMNS,
        title=f"Modification History: {order_id}",
        wide_columns=_HISTORY_WIDE_COLUMNS,
        detail_renderer=_render_history_detail,
    )


@modifications_app.command(name="calculate")
@cli_error_handler
def calculate_modification(
    ctx: typer.Context,
    portfolio_id: str = typer.Argument(help=_PORTFOLIO_HELP),
    order_id: str = typer.Argument(help=_ORDER_HELP),
    payload: Optional[str] = typer.Option(None, "--payload", help=_PAYLOAD_HELP),
) -> None:
    """Calculate a modification preview."""
    cli_ctx: CliContext = ctx.obj
    body = require_payload(payload)
    client = make_client(cli_ctx)
    request = ModificationCalculationRequest.model_validate(body)
    calculated = client.order_modifications.calculate_modification(
        portfolio_id, order_id, request
    )
    render(
        cli_ctx.output_format,
        calculated,
        _CALC_COLUMNS,
        title=f"Calculated Modification: {order_id}",
    )


@modifications_app.command(name="modify")
@cli_error_handler
def modify_order(
    ctx: typer.Context,
    portfolio_id: str = typer.Argument(help=_PORTFOLIO_HELP),
    order_id: str = typer.Argument(help=_ORDER_HELP),
    payload: Optional[str] = typer.Option(None, "--payload", help=_PAYLOAD_HELP),
) -> None:
    """Modify an order (triggers 2FA approval flow)."""
    cli_ctx: CliContext = ctx.obj
    body = require_payload(payload)
    client = make_client(cli_ctx)
    request = ModificationRequest.model_validate(body)
    print_info("Waiting for 2FA approval on your device\u2026")
    modified = client.order_modifications.modify_order(portfolio_id, order_id, request)
    print_success(f"Order {order_id} modified")
    render(
        cli_ctx.output_format,
        modified,
        (
            ColumnDef("ID", lambda row: row.id),
            ColumnDef("Status", lambda row: row.status.value),
        ),
        title=f"Modified Order: {order_id}",
    )
