"""Account Transactions CLI subcommand — list account transaction history."""

from typing import Optional

import typer

from smartbroker_plus_sdk._cli._client_factory import make_client
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._error_handler import cli_error_handler
from smartbroker_plus_sdk._cli._factory import make_group
from smartbroker_plus_sdk._cli._output import ColumnDef, ListView, render_list
from smartbroker_plus_sdk._cli._prompts import prompt_if_missing
from smartbroker_plus_sdk._models._account_transactions import RestAccountTransaction

account_transactions_app = make_group(help="Account transaction commands.")

_ACCOUNT_TRANSACTIONS_VIEW: ListView[RestAccountTransaction] = ListView(
    title="Account Transactions",
    standard=(
        ColumnDef("Transaction ID", lambda row: row.transaction_id or ""),
        ColumnDef("Amount", lambda row: row.amount or ""),
        ColumnDef("Value Date", lambda row: row.value_date or ""),
        ColumnDef("Booking Date", lambda row: row.booking_date or ""),
        ColumnDef(
            "Transaction Type",
            lambda row: row.transaction_type.value if row.transaction_type else "",
        ),
    ),
    wide=(
        ColumnDef("Counterparty Name", lambda row: row.counter_party_name or ""),
        ColumnDef("Booking Text", lambda row: row.booking_text or ""),
        ColumnDef("Account Number", lambda row: row.account_number or ""),
    ),
)


@account_transactions_app.command(name="list")
@cli_error_handler
def list_account_transactions(
    ctx: typer.Context,
    account_id: str = typer.Argument(
        ..., help="Cash settlement account ID (Portfolio.accounts[].accountId)."
    ),
    portfolio_id: Optional[str] = typer.Option(
        None, "--portfolio-id", help="Portfolio ID."
    ),
) -> None:
    """List account transactions for a given account."""
    cli_ctx: CliContext = ctx.obj
    resolved_portfolio_id = prompt_if_missing(portfolio_id, "Portfolio ID")
    client = make_client(cli_ctx)
    response = client.account_transactions.get_account_transactions(
        resolved_portfolio_id, account_id=account_id
    )
    total = response.total_rows or len(response.account_transaction_list)
    render_list(
        cli_ctx,
        response.account_transaction_list,
        total=total,
        view=_ACCOUNT_TRANSACTIONS_VIEW,
    )
