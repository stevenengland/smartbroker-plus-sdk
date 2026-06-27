"""Orders modification CLI sub-app — properties, history, calculate, modify."""

import logging
from typing import Optional

import typer
from rich.console import Console

from smartbroker_plus_sdk._cli._client_factory import make_client
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._error_handler import cli_error_handler
from smartbroker_plus_sdk._cli._factory import make_group
from smartbroker_plus_sdk._cli._options import portfolio_option
from smartbroker_plus_sdk._cli._order_confirm import ConfirmResult, confirm_modification
from smartbroker_plus_sdk._cli._order_views import ORDER_VIEW
from smartbroker_plus_sdk._cli._output import (
    ColumnDef,
    ListView,
    render_detail,
    render_list,
)
from smartbroker_plus_sdk._cli._payload_loader import load_payload
from smartbroker_plus_sdk._cli._two_factor_resolver import resolve_two_factor_source
from smartbroker_plus_sdk._models._modifications import (
    CalculatedModificationValuesResponse,
)
from smartbroker_plus_sdk.trading import (
    ModificationCalculationRequest,
    ModificationHistoryEntry,
    ModificationProperties,
    ModificationRequest,
)

_logger = logging.getLogger(__name__)

orders_modification_app = make_group(help="Order modification commands.")

_EMPTY_MARKER = "-"
_ORDER_HELP = "Order ID."
_ORDER_NUMBER_HELP = "Order number."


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


def _render_calculated_modification_detail(
    response: CalculatedModificationValuesResponse,
) -> None:
    mod_values = response.modification_values
    console = Console()
    console.print("[bold]─── Identity ───[/bold]")
    console.print(f"  Request ID: {mod_values.exante_request_id or _EMPTY_MARKER}")
    console.print("[bold]─── Modification params ───[/bold]")
    console.print(
        f"  Model: {mod_values.model.value if mod_values.model else _EMPTY_MARKER}"
    )
    console.print(
        f"  Limit: {_EMPTY_MARKER if mod_values.limit is None else mod_values.limit}"
    )
    console.print(
        f"  Stop Limit: {_EMPTY_MARKER if mod_values.stop_limit is None else mod_values.stop_limit}"
    )
    console.print(
        f"  Trailing Stop: "
        f"{_EMPTY_MARKER if mod_values.trailing_stop is None else mod_values.trailing_stop}"
    )
    console.print(
        f"  Trailing Stop Type: "
        f"{mod_values.trailing_stop_type.value if mod_values.trailing_stop_type else _EMPTY_MARKER}"
    )
    console.print("[bold]─── Validity ───[/bold]")
    console.print(
        f"  Type: {mod_values.validity_type.value if mod_values.validity_type else _EMPTY_MARKER}"
    )
    console.print(f"  Date Time: {mod_values.validity_date_time or _EMPTY_MARKER}")


CALCULATED_MODIFICATION_VIEW: ListView[CalculatedModificationValuesResponse] = ListView(
    title="Calculated Modification",
    standard=(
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
            lambda row: (
                _EMPTY_MARKER
                if row.modification_values.limit is None
                else row.modification_values.limit
            ),
        ),
        ColumnDef(
            "Stop Limit",
            lambda row: (
                _EMPTY_MARKER
                if row.modification_values.stop_limit is None
                else row.modification_values.stop_limit
            ),
        ),
        ColumnDef(
            "Validity Type",
            lambda row: (
                row.modification_values.validity_type.value
                if row.modification_values.validity_type
                else _EMPTY_MARKER
            ),
        ),
    ),
    wide=(
        ColumnDef(
            "Validity Date Time",
            lambda row: row.modification_values.validity_date_time or _EMPTY_MARKER,
        ),
        ColumnDef(
            "Trailing Stop",
            lambda row: (
                _EMPTY_MARKER
                if row.modification_values.trailing_stop is None
                else row.modification_values.trailing_stop
            ),
        ),
        ColumnDef(
            "Trailing Stop Type",
            lambda row: (
                row.modification_values.trailing_stop_type.value
                if row.modification_values.trailing_stop_type
                else _EMPTY_MARKER
            ),
        ),
        ColumnDef(
            "Request ID",
            lambda row: row.modification_values.exante_request_id or _EMPTY_MARKER,
        ),
    ),
    detail=_render_calculated_modification_detail,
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
    order_id: str = typer.Argument(help=_ORDER_HELP),
    portfolio: str = portfolio_option(),
) -> None:
    """Get modification properties for an order."""
    cli_ctx: CliContext = ctx.obj
    client = make_client(cli_ctx)
    props = client.order_modifications.get_modification_properties(portfolio, order_id)
    render_detail(cli_ctx, props, view=PROPS_VIEW)


@orders_modification_app.command(name="history")
@cli_error_handler
def show_history(
    ctx: typer.Context,
    order_number: str = typer.Argument(help=_ORDER_NUMBER_HELP),
    portfolio: str = portfolio_option(),
) -> None:
    """Get modification history for an order."""
    cli_ctx: CliContext = ctx.obj
    client = make_client(cli_ctx)
    history = client.order_modifications.get_modification_history(
        portfolio, order_number
    )
    entries = history.modification_history
    render_list(cli_ctx, entries, total=len(entries), view=HISTORY_VIEW)


@orders_modification_app.command(name="calculate")
@cli_error_handler
def calculate_modification(
    ctx: typer.Context,
    order_id: str = typer.Argument(help=_ORDER_HELP),
    order_data_file: str = typer.Option(
        ..., "--order-data-file", help="Modification request JSON file (- for stdin)."
    ),
    portfolio: str = portfolio_option(),
) -> None:
    """Calculate a modification preview."""
    cli_ctx: CliContext = ctx.obj
    payload = load_payload(order_data_file)
    request = ModificationCalculationRequest.model_validate(payload)
    client = make_client(cli_ctx)
    calculated = client.order_modifications.calculate_modification(
        portfolio, order_id, request
    )
    render_detail(cli_ctx, calculated, view=CALCULATED_MODIFICATION_VIEW)


@orders_modification_app.command(name="modify")
@cli_error_handler
def modify_order(
    ctx: typer.Context,
    order_id: str = typer.Argument(help=_ORDER_HELP),
    order_data_file: str = typer.Option(
        ..., "--order-data-file", help="Modification request JSON file (- for stdin)."
    ),
    yes: bool = typer.Option(False, "--yes", "-y", help="Skip confirmation prompt."),
    two_fa_token: Optional[str] = typer.Option(
        None, "--2fa-token", help="2FA token ID (bypasses cache lookup)."
    ),
    portfolio: str = portfolio_option(),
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

    portfolio_source = ctx.get_parameter_source("portfolio")
    portfolio_from_env = (
        portfolio_source is not None and portfolio_source.name == "ENVIRONMENT"
    )

    confirm_result = confirm_modification(
        order_data_dict,
        modification_values_dict,
        auto_yes=yes,
        portfolio=portfolio,
        portfolio_from_env=portfolio_from_env,
    )
    if confirm_result != ConfirmResult.CONFIRMED:
        _logger.info("user declined modification")
        if confirm_result == ConfirmResult.DECLINED:
            typer.echo("aborted by user")
        elif confirm_result == ConfirmResult.NON_TTY:
            typer.echo("pass --yes to modify in a non-interactive context")
        raise typer.Exit(0)

    client = make_client(cli_ctx, two_factor_source=tfa_source)
    order = client.order_modifications.modify_order(portfolio, order_id, request)
    render_detail(cli_ctx, order, view=ORDER_VIEW)
