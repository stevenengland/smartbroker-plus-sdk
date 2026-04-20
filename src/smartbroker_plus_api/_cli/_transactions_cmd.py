"""Transactions CLI subcommands — list-pending and status."""

import typer
from rich.console import Console

from smartbroker_plus_api._cli._client_factory import make_client
from smartbroker_plus_api._cli._context import CliContext
from smartbroker_plus_api._cli._detail_renderers import register_detail_renderer
from smartbroker_plus_api._cli._error_handler import cli_error_handler
from smartbroker_plus_api._cli._output import ColumnDef, render
from smartbroker_plus_api._models._transactions import Transaction

transactions_app = typer.Typer(help="Transaction commands.")

_EMPTY_MARKER = "-"

_COLUMNS = (
    ColumnDef("ID", lambda row: row.id),
    ColumnDef("Title", lambda row: row.title),
    ColumnDef("Status", lambda row: row.status.value),
    ColumnDef("Mode", lambda row: row.mode.value),
    ColumnDef("Created", lambda row: str(row.created_at)),
)

_WIDE_COLUMNS = (
    ColumnDef("ProfileID", lambda row: row.profile_id),
    ColumnDef("CorrelationID", lambda row: row.correlation_id or _EMPTY_MARKER),
)


def _render_transaction_detail(txn: Transaction) -> None:
    console = Console()
    console.print(f"[bold]ID:[/bold] {txn.id}")
    console.print(f"[bold]Title:[/bold] {txn.title}")
    console.print(f"[bold]Status:[/bold] {txn.status.value}")
    console.print(f"[bold]Mode:[/bold] {txn.mode.value}")
    console.print(f"[bold]Created:[/bold] {txn.created_at}")
    if txn.details:
        console.print("[bold]Details:[/bold]")
        for detail_item in txn.details:
            console.print(f"  {detail_item.key}: {detail_item.value}")


register_detail_renderer(Transaction, _render_transaction_detail)


@transactions_app.command(name="list-pending")
@cli_error_handler
def list_pending(ctx: typer.Context) -> None:
    """List pending TAN transactions."""
    cli_ctx: CliContext = ctx.obj
    client = make_client(cli_ctx)
    pending = client.transactions.list_pending()
    render(
        cli_ctx.output_format,
        pending,
        _COLUMNS,
        title="Pending Transactions",
        wide_columns=_WIDE_COLUMNS,
        detail_renderer=_render_transaction_detail,
    )


@transactions_app.command(name="status")
@cli_error_handler
def show_status(
    ctx: typer.Context,
    transaction_id: str = typer.Argument(help="Transaction ID."),
) -> None:
    """Get the status of a transaction."""
    cli_ctx: CliContext = ctx.obj
    client = make_client(cli_ctx)
    txn_status = client.transactions.get_status(transaction_id)
    render(
        cli_ctx.output_format,
        txn_status,
        (ColumnDef("Status", lambda row: row.status.value),),
        title=f"Transaction {transaction_id}",
    )
