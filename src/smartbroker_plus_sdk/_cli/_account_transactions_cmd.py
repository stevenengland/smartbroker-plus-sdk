"""Account Transactions CLI subcommand — list account transaction history."""

from collections.abc import Mapping, Sequence
from datetime import date, datetime
from typing import Optional, TypeVar

import typer
from pydantic import BaseModel

from smartbroker_plus_sdk._cli._client_factory import make_client
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._error_handler import cli_error_handler
from smartbroker_plus_sdk._cli._factory import make_group
from smartbroker_plus_sdk._cli._options import (
    page_offset_option,
    page_size_option,
    portfolio_option,
)
from smartbroker_plus_sdk._cli._output import ColumnDef, ListView, render_list
from smartbroker_plus_sdk._models._account_transactions import RestAccountTransaction
from smartbroker_plus_sdk._models._account_transactions_v2 import AccountTransactionV2
from smartbroker_plus_sdk._models._common import ApiVersion, TransactionDateMode
from smartbroker_plus_sdk._models._paging import Paging
from smartbroker_plus_sdk._resources._account_transactions_requests import (
    AccountTransactionListFilters,
    AccountTransactionV2ListFilters,
)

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

_API_VERSION_HELP = (
    "API version to read from. v1 is the default and its output is unchanged; "
    "v2 returns the richer nested record."
)
_V1_DEPRECATION_NOTICE = (
    "Warning: --api-version v1 reads the account-transactions endpoint the "
    "vendor's API description marks 'deprecated: true'. Pass --api-version v2 "
    "for the richer nested record; the vendor has announced no sunset date."
)
_ACCOUNT_ARGUMENT_HELP = (
    "Cash settlement account number, surfaced identically by "
    "Portfolio.accounts[].account_id and "
    "CustomerProfileAccountNumbers.account_number."
)
_ISO_DATE_HELP = "ISO date (YYYY-MM-DD)."
_V2_ONLY_SUFFIX = "Requires --api-version v2."
_DATE_MODE_HELP = (
    "Date the --from/--to window applies to: BOOKING_DATE or VALUE_DATE. "
    f"Left unset, the API applies its own default. {_V2_ONLY_SUFFIX}"
)
_SHOW_EXECUTED_HELP = (
    "Include executed transactions. Left unset, the API applies its own "
    f"default. {_V2_ONLY_SUFFIX}"
)


def _amount_text(row: AccountTransactionV2) -> str:
    """Render the signed V2 amount, which is a number rather than V1's string."""
    if row.amount is None:
        return ""
    return str(row.amount)


def _transaction_type_text(row: AccountTransactionV2) -> str:
    if row.transaction_type is None:
        return ""
    return row.transaction_type.value


def _transaction_state_text(row: AccountTransactionV2) -> str:
    if row.transaction_state is None:
        return ""
    return row.transaction_state.value


def _cancellable_text(row: AccountTransactionV2) -> str:
    if row.cancellable is None:
        return ""
    return str(row.cancellable)


def _counter_party_name(row: AccountTransactionV2) -> str:
    if row.account_details_counter_party is None:
        return ""
    return row.account_details_counter_party.customer_name or ""


def _security_isin(row: AccountTransactionV2) -> str:
    if row.security_details is None:
        return ""
    return row.security_details.isin or ""


_ACCOUNT_TRANSACTIONS_V2_VIEW: ListView[AccountTransactionV2] = ListView(
    title="Account Transactions",
    standard=(
        ColumnDef("Transaction ID", lambda row: row.internal_transaction_id or ""),
        ColumnDef("Amount", _amount_text),
        ColumnDef("Value Date", lambda row: row.value_date or ""),
        ColumnDef("Booking Date", lambda row: row.booking_date or ""),
        ColumnDef("Transaction Type", _transaction_type_text),
        ColumnDef("State", _transaction_state_text),
    ),
    wide=(
        ColumnDef("Counterparty Name", _counter_party_name),
        ColumnDef("Booking Text", lambda row: row.booking_text or ""),
        ColumnDef("ISIN", _security_isin),
        ColumnDef("Cancellable", _cancellable_text),
    ),
)


def _as_date(moment: Optional[datetime]) -> Optional[date]:
    if moment is None:
        return None
    return moment.date()


def _reject_v2_only_options(selected: Mapping[str, object]) -> None:
    """Fail rather than accept a filter the V1 endpoint has no parameter for.

    Silently dropping one would answer with an unfiltered result set that
    looks exactly like a filtered one.
    """
    named = [option for option, given in selected.items() if given is not None]
    if named:
        raise typer.BadParameter(
            f"{', '.join(named)} requires --api-version v2.",
        )


_Row = TypeVar("_Row", bound=BaseModel)


def _render_page(
    cli_ctx: CliContext,
    rows: Sequence[_Row],
    total_rows: Optional[int],
    view: ListView[_Row],
) -> None:
    """Render one page, falling back to the row count when the API omits the total."""
    render_list(cli_ctx, rows, total=total_rows or len(rows), view=view)


@account_transactions_app.command(name="list")
@cli_error_handler
def list_account_transactions(
    ctx: typer.Context,
    account_id: str = typer.Argument(..., help=_ACCOUNT_ARGUMENT_HELP),
    portfolio: str = portfolio_option(),
    page_offset: int = page_offset_option(),
    page_size: int = page_size_option(),
    api_version: ApiVersion = typer.Option(
        ApiVersion.V1,
        "--api-version",
        case_sensitive=False,
        help=_API_VERSION_HELP,
    ),
    from_date: Optional[datetime] = typer.Option(
        None,
        "--from",
        formats=["%Y-%m-%d"],
        help=f"Earliest transaction date. {_ISO_DATE_HELP} {_V2_ONLY_SUFFIX}",
    ),
    to_date: Optional[datetime] = typer.Option(
        None,
        "--to",
        formats=["%Y-%m-%d"],
        help=f"Latest transaction date. {_ISO_DATE_HELP} {_V2_ONLY_SUFFIX}",
    ),
    date_mode: Optional[TransactionDateMode] = typer.Option(
        None,
        "--date-mode",
        case_sensitive=False,
        metavar="<MODE>",
        help=_DATE_MODE_HELP,
    ),
    show_executed: Optional[bool] = typer.Option(
        None,
        "--executed/--no-executed",
        help=_SHOW_EXECUTED_HELP,
    ),
) -> None:
    """List account transactions for a given account."""
    cli_ctx: CliContext = ctx.obj
    if api_version != ApiVersion.V2:
        _reject_v2_only_options(
            {
                "--from": from_date,
                "--to": to_date,
                "--date-mode": date_mode,
                "--executed/--no-executed": show_executed,
            }
        )
    client = make_client(cli_ctx)
    paging = Paging(page_offset=page_offset, page_size=page_size)
    if api_version == ApiVersion.V2:
        v2_response = client.account_transactions.get_account_transactions_v2(
            portfolio,
            account_number=account_id,
            filters=AccountTransactionV2ListFilters(
                paging=paging,
                date_from=_as_date(from_date),
                date_to=_as_date(to_date),
                date_mode=date_mode,
                show_executed_transactions=show_executed,
            ),
        )
        _render_page(
            cli_ctx,
            v2_response.account_transaction_list,
            v2_response.total_rows,
            _ACCOUNT_TRANSACTIONS_V2_VIEW,
        )
        return
    typer.echo(_V1_DEPRECATION_NOTICE, err=True)
    v1_response = client.account_transactions.get_account_transactions(
        portfolio,
        account_id=account_id,
        filters=AccountTransactionListFilters(paging=paging),
    )
    _render_page(
        cli_ctx,
        v1_response.account_transaction_list,
        v1_response.total_rows,
        _ACCOUNT_TRANSACTIONS_VIEW,
    )
