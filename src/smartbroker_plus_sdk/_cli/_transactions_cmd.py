"""Transactions CLI subcommands — list-pending and status."""

import typer
from rich.console import Console

from smartbroker_plus_sdk._cli._client_factory import make_client
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._error_handler import cli_error_handler
from smartbroker_plus_sdk._cli._factory import make_group
from smartbroker_plus_sdk._cli._output import (
    ColumnDef,
    ListView,
    render_detail,
    render_list,
)
from smartbroker_plus_sdk import Transaction, TransactionStatus

transactions_app = make_group(help="Transaction commands.")

_EMPTY_MARKER = "-"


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


TRANSACTION_VIEW: ListView[Transaction] = ListView(
    title="Pending Transactions",
    standard=(
        ColumnDef("ID", lambda row: row.id),
        ColumnDef("Title", lambda row: row.title),
        ColumnDef("Status", lambda row: row.status.value),
        ColumnDef("Mode", lambda row: row.mode.value),
        ColumnDef("Created", lambda row: str(row.created_at)),
    ),
    wide=(
        ColumnDef("Profile ID", lambda row: row.profile_id),
        ColumnDef("Correlation ID", lambda row: row.correlation_id or _EMPTY_MARKER),
    ),
    detail=_render_transaction_detail,
)

STATUS_VIEW: ListView[TransactionStatus] = ListView(
    title="Transaction Status",
    standard=(ColumnDef("Status", lambda row: row.status.value),),
)


@transactions_app.command(name="list-pending")
@cli_error_handler
def list_pending(ctx: typer.Context) -> None:
    """List pending TAN transactions."""
    cli_ctx: CliContext = ctx.obj
    client = make_client(cli_ctx)
    pending = client.transactions.list_pending()
    render_list(cli_ctx, pending, total=len(pending), view=TRANSACTION_VIEW)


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
    render_detail(cli_ctx, txn_status, view=STATUS_VIEW)
