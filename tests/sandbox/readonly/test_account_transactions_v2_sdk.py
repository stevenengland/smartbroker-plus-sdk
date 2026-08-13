"""Readonly sandbox: the V2 account-transactions SDK surface and its CLI.

The raw probe beside this module (``test_account_transactions_v2_list.py``)
settles what the *endpoint* does. This one asserts that the SDK method and
the CLI reach it the same way — same path, same query vocabulary, same
parsed shape — so a divergence between what was probed and what the SDK
actually sends surfaces here rather than in a caller's program.

Every call is a non-mutating ``GET``. The tier skips as a whole when no
sandbox credentials are configured.
"""

from __future__ import annotations

import json
import os
import subprocess
from collections.abc import Callable

from smartbroker_plus_sdk import (
    AccountTransactionsV2,
    AccountTransactionV2ListFilters,
    Paging,
    SmartbrokerClient,
    SortDirection,
    TransactionSortField,
)

_PAGE_SIZE = 5


def _v2_page(
    client: SmartbrokerClient,
    portfolio_id: str,
    account_number: str,
    *,
    page_offset: int = 1,
    sort_direction: SortDirection = SortDirection.ASC,
) -> AccountTransactionsV2:
    return client.account_transactions.get_account_transactions_v2(
        portfolio_id,
        account_number=account_number,
        filters=AccountTransactionV2ListFilters(
            paging=Paging(page_offset=page_offset, page_size=_PAGE_SIZE),
            sort_direction=sort_direction,
            sort_fields=[TransactionSortField.BOOKING_DATE],
        ),
    )


def _booking_dates(result: AccountTransactionsV2) -> list[str | None]:
    return [row.booking_date for row in result.account_transaction_list]


def _transaction_ids(result: AccountTransactionsV2) -> list[str | None]:
    return [row.internal_transaction_id for row in result.account_transaction_list]


def test_the_sdk_method_returns_the_parsed_v2_model(
    sandbox_client: SmartbrokerClient,
    sandbox_portfolio_id: str,
    sandbox_cash_account_id: str,
) -> None:
    result = sandbox_client.account_transactions.get_account_transactions_v2(
        sandbox_portfolio_id, account_number=sandbox_cash_account_id
    )

    assert isinstance(result, AccountTransactionsV2)
    assert result.account_transaction_list is not None


def test_total_rows_counts_the_whole_result_set(
    sandbox_client: SmartbrokerClient,
    sandbox_portfolio_id: str,
    sandbox_cash_account_id: str,
) -> None:
    """The page is bounded but the count is not — as the raw probe recorded."""
    page = _v2_page(sandbox_client, sandbox_portfolio_id, sandbox_cash_account_id)

    assert page.total_rows is not None
    assert len(page.account_transaction_list) <= _PAGE_SIZE
    assert page.total_rows > _PAGE_SIZE


def test_the_sort_direction_the_sdk_sends_is_honoured(
    sandbox_client: SmartbrokerClient,
    sandbox_portfolio_id: str,
    sandbox_cash_account_id: str,
) -> None:
    """Proves the SDK spells the sort parameter the way the server reads it.

    The SDK sends ``sortFields`` with the enum-member values and an uppercase
    ``sortDirection``. If either spelling were wrong the server would answer
    200 with an unsorted set — so an inverted first row is the evidence that
    the parameters actually arrived.
    """
    ascending = _v2_page(
        sandbox_client,
        sandbox_portfolio_id,
        sandbox_cash_account_id,
        sort_direction=SortDirection.ASC,
    )
    descending = _v2_page(
        sandbox_client,
        sandbox_portfolio_id,
        sandbox_cash_account_id,
        sort_direction=SortDirection.DESC,
    )

    first_ascending = _booking_dates(ascending)[0]
    first_descending = _booking_dates(descending)[0]
    assert first_ascending is not None
    assert first_descending is not None
    assert first_ascending < first_descending


def test_page_offset_advances_as_a_row_cursor(
    sandbox_client: SmartbrokerClient,
    sandbox_portfolio_id: str,
    sandbox_cash_account_id: str,
) -> None:
    """The SDK's ``Paging`` is a row cursor here too, not a page number.

    Asserted as set overlap rather than row-for-row identity: the sort key is
    ``BOOKING_DATE``, which ties heavily across the account's rows, and the
    endpoint promises no tie-break — so two requests may legitimately order
    equal-date rows differently.
    """
    first = _v2_page(
        sandbox_client, sandbox_portfolio_id, sandbox_cash_account_id, page_offset=1
    )
    second = _v2_page(
        sandbox_client, sandbox_portfolio_id, sandbox_cash_account_id, page_offset=2
    )

    first_ids = set(_transaction_ids(first))
    second_ids = set(_transaction_ids(second))
    assert len(first_ids) == _PAGE_SIZE, "the account returned a short first page"
    assert len(second_ids) == _PAGE_SIZE, "the account returned a short second page"

    assert len(first_ids & second_ids) == _PAGE_SIZE - 1, (
        "Advancing the offset by one row did not re-read all but one row, so "
        "the SDK's paging does not match the endpoint's row cursor"
    )


def test_the_nested_blocks_bind_against_live_data(
    sandbox_client: SmartbrokerClient,
    sandbox_portfolio_id: str,
    sandbox_cash_account_id: str,
) -> None:
    """The committed corpus is a snapshot; this asserts the model still fits.

    ``deviseDetails`` and ``cancellationType`` are deliberately not asserted:
    the sandbox account has never produced either, which is why they are
    covered by an explicitly synthetic unit fixture instead.
    """
    page = _v2_page(sandbox_client, sandbox_portfolio_id, sandbox_cash_account_id)

    rows = page.account_transaction_list
    assert rows, "The sandbox account returned no transactions to bind against"
    assert any(row.account_details is not None for row in rows)
    assert any(row.transaction_state is not None for row in rows)
    assert any(row.transaction_type is not None for row in rows)


def test_the_v1_method_still_answers_alongside_v2(
    sandbox_client: SmartbrokerClient,
    sandbox_portfolio_id: str,
    sandbox_cash_account_id: str,
) -> None:
    """Swagger marks V1 deprecated; the server does not agree, and V2 is additive."""
    v1 = sandbox_client.account_transactions.get_account_transactions(
        sandbox_portfolio_id, account_id=sandbox_cash_account_id
    )
    v2 = sandbox_client.account_transactions.get_account_transactions_v2(
        sandbox_portfolio_id, account_number=sandbox_cash_account_id
    )

    assert v1.account_transaction_list is not None
    assert v2.account_transaction_list is not None


CliRunner = Callable[..., "subprocess.CompletedProcess[str]"]


def test_account_transactions_list_v2_cli(run_sandbox_cli: CliRunner) -> None:
    portfolio_id = os.environ["SB_SANDBOX_PORTFOLIO_ID"]
    account_id = os.environ["SB_SANDBOX_CASH_ACCOUNT_ID"]

    result = run_sandbox_cli(
        "account-transactions",
        "list",
        account_id,
        "--portfolio",
        portfolio_id,
        "--api-version",
        "v2",
    )

    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    assert result.stdout.strip(), "expected non-empty output"


def test_the_v2_cli_json_output_carries_the_v2_record(
    run_sandbox_cli: CliRunner,
) -> None:
    """The V2 shape reaches automation intact — and only when asked for."""
    portfolio_id = os.environ["SB_SANDBOX_PORTFOLIO_ID"]
    account_id = os.environ["SB_SANDBOX_CASH_ACCOUNT_ID"]

    result = run_sandbox_cli(
        "-o",
        "json",
        "account-transactions",
        "list",
        account_id,
        "--portfolio",
        portfolio_id,
        "--api-version",
        "v2",
    )

    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    rendered = json.loads(result.stdout)
    assert rendered, "expected at least one transaction row"
    assert "internalTransactionId" in rendered[0]


def test_the_cli_default_still_returns_the_v1_shape(
    run_sandbox_cli: CliRunner,
) -> None:
    """No selector means V1, whose JSON keys automation already depends on."""
    portfolio_id = os.environ["SB_SANDBOX_PORTFOLIO_ID"]
    account_id = os.environ["SB_SANDBOX_CASH_ACCOUNT_ID"]

    result = run_sandbox_cli(
        "-o",
        "json",
        "account-transactions",
        "list",
        account_id,
        "--portfolio",
        portfolio_id,
    )

    assert result.returncode == 0, f"stdout={result.stdout!r}\nstderr={result.stderr!r}"
    rendered = json.loads(result.stdout)
    assert rendered, "expected at least one transaction row"
    assert "transactionId" in rendered[0]
    assert "internalTransactionId" not in rendered[0]
