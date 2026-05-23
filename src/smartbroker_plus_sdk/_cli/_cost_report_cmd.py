"""Cost report CLI subcommand — estimate."""

import typer
from rich.console import Console

from smartbroker_plus_sdk._cli._client_factory import make_client
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._error_handler import cli_error_handler
from smartbroker_plus_sdk._cli._factory import make_group
from smartbroker_plus_sdk._cli._options import portfolio_option
from smartbroker_plus_sdk._cli._output import (
    ColumnDef,
    ListView,
    render_detail,
    render_list,
)
from smartbroker_plus_sdk._cli._output_format import OutputFormat
from smartbroker_plus_sdk.account import CostReport, CostReportPosition

cost_report_app = make_group(help="Cost report commands.")

_EMPTY_MARKER = "-"


def _render_cost_report_detail(report: CostReport) -> None:
    console = Console()
    if report.order_data:
        console.print("[bold]─── Order Data ───[/bold]")
        console.print(f"  ISIN: {report.order_data.isin or _EMPTY_MARKER}")
        console.print(f"  Exchange: {report.order_data.exchange or _EMPTY_MARKER}")
        console.print(f"  Numbers: {report.order_data.numbers or _EMPTY_MARKER}")
        console.print(f"  Price: {report.order_data.price or _EMPTY_MARKER}")
    if report.costs_data:
        console.print("[bold]─── Costs ───[/bold]")
        for cost in report.costs_data:
            pos_type = cost.position_type.value if cost.position_type else _EMPTY_MARKER
            console.print(
                f"  {pos_type}: {cost.amount or _EMPTY_MARKER}"
                f" ({cost.percentage or _EMPTY_MARKER}%)"
            )


COST_REPORT_VIEW: ListView[CostReport] = ListView(
    title="Cost Report",
    standard=(
        ColumnDef(
            "Type",
            lambda _: _EMPTY_MARKER,
        ),
    ),
    detail=_render_cost_report_detail,
)

COST_ITEM_VIEW: ListView[CostReportPosition] = ListView(
    title="Cost Report",
    standard=(
        ColumnDef(
            "Type",
            lambda row: row.position_type.value if row.position_type else _EMPTY_MARKER,
        ),
        ColumnDef("Amount", lambda row: row.amount or _EMPTY_MARKER),
        ColumnDef("Percentage", lambda row: row.percentage or _EMPTY_MARKER),
    ),
)


@cost_report_app.command(name="estimate")
@cli_error_handler
def estimate(
    ctx: typer.Context,
    portfolio: str = portfolio_option(),
    exante_request_id: str = typer.Option(
        ..., "--exante-request-id", help="Exante request ID from order calculation."
    ),
) -> None:
    """Get cost estimation for an order."""
    cli_ctx: CliContext = ctx.obj
    client = make_client(cli_ctx)
    report = client.cost_report.get_cost_estimation(
        portfolio_id=portfolio,
        exante_request_id=exante_request_id,
    )
    if cli_ctx.output_format in (OutputFormat.JSON, OutputFormat.DETAIL):
        render_detail(cli_ctx, report, view=COST_REPORT_VIEW)
    else:
        render_list(
            cli_ctx,
            report.costs_data,
            total=len(report.costs_data),
            view=COST_ITEM_VIEW,
        )
