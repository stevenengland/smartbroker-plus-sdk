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
from datetime import date

from smartbroker_plus_sdk import (
    AccountTransactionsV2,
    AccountTransactionV2ListFilters,
    Paging,
    SmartbrokerClient,
    SortDirection,
    TransactionDateMode,
    TransactionSortField,
)

_PAGE_SIZE = 5
_WALK_PAGE_SIZE = 100
# The window the spike measured the filters against; the counts it recorded
# drift with the account, the narrowing does not.
_WINDOW_FROM = date(2026, 8, 1)
_WINDOW_TO = date(2026, 8, 13)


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


def _total_rows(
    client: SmartbrokerClient,
    portfolio_id: str,
    account_number: str,
    filters: AccountTransactionV2ListFilters | None = None,
) -> int:
    """Return the whole-result-set count for one filter combination."""
    result = client.account_transactions.get_account_transactions_v2(
        portfolio_id,
        account_number=account_number,
        filters=filters,
    )
    assert result.total_rows is not None
    return result.total_rows


def test_the_date_window_the_sdk_sends_narrows_the_result_set(
    sandbox_client: SmartbrokerClient,
    sandbox_portfolio_id: str,
    sandbox_cash_account_id: str,
) -> None:
    """``date`` objects must arrive ISO-formatted, or the window is ignored."""
    unbounded = _total_rows(
        sandbox_client, sandbox_portfolio_id, sandbox_cash_account_id
    )
    windowed = _total_rows(
        sandbox_client,
        sandbox_portfolio_id,
        sandbox_cash_account_id,
        AccountTransactionV2ListFilters(date_from=_WINDOW_FROM, date_to=_WINDOW_TO),
    )

    assert unbounded > 0, "The sandbox account returned no transactions at all"
    assert windowed < unbounded, (
        "The date window did not narrow the result set, so the server did not "
        "read what the SDK sent"
    )


def test_each_date_bound_narrows_the_result_set_on_its_own(
    sandbox_client: SmartbrokerClient,
    sandbox_portfolio_id: str,
    sandbox_cash_account_id: str,
) -> None:
    """The SDK exposes the bounds separately, so each must work alone."""
    unbounded = _total_rows(
        sandbox_client, sandbox_portfolio_id, sandbox_cash_account_id
    )
    from_only = _total_rows(
        sandbox_client,
        sandbox_portfolio_id,
        sandbox_cash_account_id,
        AccountTransactionV2ListFilters(date_from=_WINDOW_FROM),
    )
    to_only = _total_rows(
        sandbox_client,
        sandbox_portfolio_id,
        sandbox_cash_account_id,
        AccountTransactionV2ListFilters(date_to=_WINDOW_FROM),
    )

    assert from_only < unbounded
    assert to_only < unbounded


def test_the_date_mode_the_sdk_sends_moves_the_window(
    sandbox_client: SmartbrokerClient,
    sandbox_portfolio_id: str,
    sandbox_cash_account_id: str,
) -> None:
    """Booking and value dates diverge on this account, which is the evidence."""
    by_booking = _total_rows(
        sandbox_client,
        sandbox_portfolio_id,
        sandbox_cash_account_id,
        AccountTransactionV2ListFilters(
            date_from=_WINDOW_FROM,
            date_to=_WINDOW_TO,
            date_mode=TransactionDateMode.BOOKING_DATE,
        ),
    )
    by_value = _total_rows(
        sandbox_client,
        sandbox_portfolio_id,
        sandbox_cash_account_id,
        AccountTransactionV2ListFilters(
            date_from=_WINDOW_FROM,
            date_to=_WINDOW_TO,
            date_mode=TransactionDateMode.VALUE_DATE,
        ),
    )

    assert by_booking != by_value, (
        "The two date modes returned the same count, so the parameter was "
        "either not sent or no longer distinguishable on this account"
    )


def test_excluding_executed_transactions_empties_the_result_set(
    sandbox_client: SmartbrokerClient,
    sandbox_portfolio_id: str,
    sandbox_cash_account_id: str,
) -> None:
    """A ``False`` that never reached the wire would return every row instead."""
    excluded = _total_rows(
        sandbox_client,
        sandbox_portfolio_id,
        sandbox_cash_account_id,
        AccountTransactionV2ListFilters(show_executed_transactions=False),
    )
    included = _total_rows(
        sandbox_client,
        sandbox_portfolio_id,
        sandbox_cash_account_id,
        AccountTransactionV2ListFilters(show_executed_transactions=True),
    )

    assert included > 0
    assert excluded < included, (
        "Excluding executed transactions returned as many rows as including "
        "them, so the false-valued flag was dropped on the way out"
    )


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


def test_the_v2_cli_filter_options_narrow_the_live_result_set(
    run_sandbox_cli: CliRunner,
) -> None:
    """The CLI path carries the filters as far as the SDK path does."""
    portfolio_id = os.environ["SB_SANDBOX_PORTFOLIO_ID"]
    account_id = os.environ["SB_SANDBOX_CASH_ACCOUNT_ID"]
    common = (
        "-o",
        "json",
        "account-transactions",
        "list",
        account_id,
        "--portfolio",
        portfolio_id,
        "--api-version",
        "v2",
        "--page-size",
        "999",
    )

    unfiltered = run_sandbox_cli(*common)
    windowed = run_sandbox_cli(
        *common,
        "--from",
        _WINDOW_FROM.isoformat(),
        "--to",
        _WINDOW_TO.isoformat(),
    )

    assert unfiltered.returncode == 0, unfiltered.stderr
    assert windowed.returncode == 0, windowed.stderr
    assert len(json.loads(windowed.stdout)) < len(json.loads(unfiltered.stdout))


def test_a_v2_filter_option_is_refused_under_the_v1_default(
    run_sandbox_cli: CliRunner,
) -> None:
    """V1 has no date window, so the CLI must refuse rather than answer unfiltered."""
    portfolio_id = os.environ["SB_SANDBOX_PORTFOLIO_ID"]
    account_id = os.environ["SB_SANDBOX_CASH_ACCOUNT_ID"]

    result = run_sandbox_cli(
        "account-transactions",
        "list",
        account_id,
        "--portfolio",
        portfolio_id,
        "--from",
        _WINDOW_FROM.isoformat(),
    )

    assert result.returncode != 0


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


def test_a_full_walk_yields_every_transaction_the_account_reports(
    sandbox_client: SmartbrokerClient,
    sandbox_portfolio_id: str,
    sandbox_cash_account_id: str,
) -> None:
    """``iter_all_v2`` covers the whole set the endpoint counts, without repeats.

    The distinct count is what matters: a walk that mistakes the row cursor
    for a page index re-reads overlapping rows, so it can yield ``total_rows``
    transactions while having seen only a fraction of them.
    """
    counted = sandbox_client.account_transactions.get_account_transactions_v2(
        sandbox_portfolio_id,
        account_number=sandbox_cash_account_id,
        filters=AccountTransactionV2ListFilters(paging=Paging(page_size=1)),
    )
    assert counted.total_rows is not None

    walked = list(
        sandbox_client.account_transactions.iter_all_v2(
            sandbox_portfolio_id,
            sandbox_cash_account_id,
            page_size=_WALK_PAGE_SIZE,
        ),
    )

    walked_ids = [row.internal_transaction_id for row in walked]
    assert all(walked_id is not None for walked_id in walked_ids)
    assert len(set(walked_ids)) == counted.total_rows
