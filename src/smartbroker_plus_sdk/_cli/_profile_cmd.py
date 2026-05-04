"""Profile CLI subcommand — retrieve account numbers for the authenticated user."""

import typer
from rich.console import Console

from smartbroker_plus_sdk._cli._client_factory import make_client
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._error_handler import cli_error_handler
from smartbroker_plus_sdk._cli._factory import make_group
from smartbroker_plus_sdk._cli._output import ColumnDef, ListView, render_list
from smartbroker_plus_sdk._models._profile import CustomerProfileAccountNumbers

profile_app = make_group(help="Profile commands.")


def _render_account_numbers_detail(record: CustomerProfileAccountNumbers) -> None:
    console = Console()
    console.print(f"  AccountNumber: {record.account_number}")
    console.print(f"  CustodyAccountNumber: {record.custody_account_number}")
    console.print(f"  CustomerNumber: {record.customer_number}")


_PROFILE_VIEW: ListView[CustomerProfileAccountNumbers] = ListView(
    title="Account Numbers",
    standard=(
        ColumnDef("Account Number", lambda row: row.account_number),
        ColumnDef("Custody Account Number", lambda row: row.custody_account_number),
        ColumnDef("Customer Number", lambda row: row.customer_number),
    ),
    detail=_render_account_numbers_detail,
)


@profile_app.command(name="account-numbers")
@cli_error_handler
def list_account_numbers(ctx: typer.Context) -> None:
    """List account numbers for the authenticated customer profile."""
    cli_ctx: CliContext = ctx.obj
    client = make_client(cli_ctx)
    record = client.profile.get_account_numbers()
    render_list(cli_ctx, [record], total=1, view=_PROFILE_VIEW)
