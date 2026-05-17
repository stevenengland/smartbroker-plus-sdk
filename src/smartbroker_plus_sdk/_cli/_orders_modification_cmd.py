"""Orders modification CLI sub-app — properties, history, calculate, modify."""

import logging
from typing import Optional

import typer
from rich.console import Console

from smartbroker_plus_sdk._cli._client_factory import make_client
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._error_handler import cli_error_handler
from smartbroker_plus_sdk._cli._factory import make_group
from smartbroker_plus_sdk._cli._order_confirm import ConfirmResult, confirm_modification
from smartbroker_plus_sdk._cli._output import (
    ColumnDef,
    ListView,
    render_detail,
    render_list,
)
from smartbroker_plus_sdk._cli._payload_loader import load_payload
from smartbroker_plus_sdk._cli._two_factor_resolver import resolve_two_factor_source
from smartbroker_plus_sdk.trading import (
    ModificationCalculationRequest,
    ModificationHistoryEntry,
    ModificationProperties,
    ModificationRequest,
)

_logger = logging.getLogger(__name__)

orders_modification_app = make_group(help="Order modification commands.")

from smartbroker_plus_sdk._cli._orders_cmd import CALCULATED_ORDER_VIEW, ORDER_VIEW

_EMPTY_MARKER = "-"
_PORTFOLIO_HELP = "Portfolio ID."
_ORDER_HELP = "Order ID."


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


PROPS_VIEW: ListView[ModificationProperties] = ListView(
    title="Modification Properties",
    standard=(
        ColumnDef("Order ID", lambda row: row.order_data.id),
        ColumnDef("Modifiable", lambda row: row.order_data.is_modifiable),
    ),
    wide=(
        ColumnDef("Can Change Limit", lambda row: row.capabilities.can_change_limit),
        ColumnDef(
            "Can Change Stop Limit",
            lambda row: row.capabilities.can_change_stop_limit,
        ),
        ColumnDef("Can Change Model", lambda row: row.capabilities.can_change_model),
        ColumnDef(
            "Can Change Trailing Stop",
            lambda row: row.capabilities.can_change_trailing_stop,
        ),
        ColumnDef(
            "Can Change Validity Datetime",
            lambda row: row.capabilities.can_change_validity_date_time,
        ),
    ),
    detail=_render_props_detail,
)

HISTORY_VIEW: ListView[ModificationHistoryEntry] = ListView(
    title="Modification History",
    standard=(
        ColumnDef("ID", lambda row: row.id or _EMPTY_MARKER),
        ColumnDef(
            "Status",
            lambda row: row.status.value if row.status else _EMPTY_MARKER,
        ),
        ColumnDef("Created", lambda row: row.created_on or _EMPTY_MARKER),
    ),
    wide=(
        ColumnDef("Modified", lambda row: row.modified_on or _EMPTY_MARKER),
        ColumnDef("Request Number", lambda row: row.request_number or _EMPTY_MARKER),
        ColumnDef(
            "Model",
            lambda row: row.model.value if row.model else _EMPTY_MARKER,
        ),
        ColumnDef("Limit", lambda row: row.limit or _EMPTY_MARKER),
        ColumnDef("Stop Limit", lambda row: row.stop_limit or _EMPTY_MARKER),
        ColumnDef(
            "Validity Type",
            lambda row: row.validity_type.value if row.validity_type else _EMPTY_MARKER,
        ),
    ),
    detail=_render_history_detail,
)


@orders_modification_app.command(name="properties")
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
    render_detail(cli_ctx, props, PROPS_VIEW)


@orders_modification_app.command(name="history")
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
    entries = history.modification_history
    render_list(cli_ctx, entries, total=len(entries), view=HISTORY_VIEW)


@orders_modification_app.command(name="calculate")
@cli_error_handler
def calculate_modification(
    ctx: typer.Context,
    portfolio_id: str = typer.Argument(help=_PORTFOLIO_HELP),
    order_id: str = typer.Argument(help=_ORDER_HELP),
    order_data_file: str = typer.Option(
        ..., "--order-data-file", help="Modification request JSON file (- for stdin)."
    ),
) -> None:
    """Calculate a modification preview."""
    cli_ctx: CliContext = ctx.obj
    payload = load_payload(order_data_file)
    request = ModificationCalculationRequest.model_validate(payload)
    client = make_client(cli_ctx)
    calculated = client.order_modifications.calculate_modification(
        portfolio_id, order_id, request
    )
    render_detail(cli_ctx, calculated, view=CALCULATED_ORDER_VIEW)


@orders_modification_app.command(name="modify")
@cli_error_handler
def modify_order(
    ctx: typer.Context,
    portfolio_id: str = typer.Argument(help=_PORTFOLIO_HELP),
    order_id: str = typer.Argument(help=_ORDER_HELP),
    order_data_file: str = typer.Option(
        ..., "--order-data-file", help="Modification request JSON file (- for stdin)."
    ),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation prompt."),
    two_fa_token: Optional[str] = typer.Option(
        None, "--2fa-token", help="2FA token ID (bypasses cache lookup)."
    ),
) -> None:
    """Modify an order using a cached APPROVED 2FA token."""
    cli_ctx: CliContext = ctx.obj

    tfa_source = resolve_two_factor_source(cli_ctx, override=two_fa_token)

    payload = load_payload(order_data_file)
    request = ModificationRequest.model_validate(payload)

    order_data_dict = request.order_data.model_dump(by_alias=False)
    modification_values_dict = request.modification_values.model_dump(
        by_alias=False, exclude_none=True
    )

    confirm_result = confirm_modification(
        order_data_dict, modification_values_dict, auto_yes=yes
    )
    if confirm_result != ConfirmResult.CONFIRMED:
        _logger.info("user declined modification")
        if confirm_result == ConfirmResult.DECLINED:
            typer.echo("aborted by user")
        elif confirm_result == ConfirmResult.NON_TTY:
            typer.echo("pass --yes to modify in a non-interactive context")
        raise typer.Exit(0)

    client = make_client(cli_ctx, two_factor_source=tfa_source)
    order = client.order_modifications.modify_order(portfolio_id, order_id, request)
    render_detail(cli_ctx, order, view=ORDER_VIEW)
