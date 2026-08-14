"""Readonly sandbox: account transactions list (V1).

Beyond the plain reachability case, this module pins the three V1 claims
the V2 reconnaissance recorded in
``docs/api_official/documentation_issues.md``: that V1 shares V2's
row-cursor paging, that no V1 twin of the V2 ``/account/{id}/transactions``
path exists, and which sort vocabulary V1 actually honours. Each was a
one-off observation before; a probe is what keeps it true.
"""

from __future__ import annotations

from smartbroker_plus_sdk import (
    AccountTransactionListFilters,
    AccountTransactions,
    Paging,
    SmartbrokerClient,
    SortDirection,
)
from tests._v1_deprecation import (  # private-import-allow: test-suite-internal helper
    v1_deprecation_muted,
)
from tests.sandbox._raw_probe import (  # private-import-allow: test-suite-internal helper
    RawGet,
)

_V1_TWIN_PATH = (
    "/b2b/api/v1/portfolios/{portfolio_id}/account/{account_number}/transactions"
)


def _booking_dates(result: AccountTransactions) -> list[str | None]:
    return [row.booking_date for row in result.account_transaction_list]


def _transaction_ids(result: AccountTransactions) -> list[str | None]:
    return [row.transaction_id for row in result.account_transaction_list]


def test_account_transactions_list(
    sandbox_client: SmartbrokerClient,
    sandbox_portfolio_id: str,
    sandbox_cash_account_id: str,
) -> None:
    with v1_deprecation_muted():
        result = sandbox_client.account_transactions.get_account_transactions(
            sandbox_portfolio_id, account_id=sandbox_cash_account_id
        )

    assert isinstance(result, AccountTransactions)
    assert result.account_transaction_list is not None


def test_v1_page_offset_counts_rows_not_pages(
    sandbox_client: SmartbrokerClient,
    sandbox_portfolio_id: str,
    sandbox_cash_account_id: str,
) -> None:
    """V1 shares V2's row-cursor paging: consecutive offsets overlap by a row.

    The recorded finding contradicts the 1-based-page-number reading under
    *Pagination query parameters* for **both** versions, so V1 needs its own
    witness rather than an inference from the V2 probe.
    """
    first = _v1_page(
        sandbox_client, sandbox_portfolio_id, sandbox_cash_account_id, page_offset=1
    )
    second = _v1_page(
        sandbox_client, sandbox_portfolio_id, sandbox_cash_account_id, page_offset=2
    )

    overlaps_by_one_row = _transaction_ids(first)[1] == _transaction_ids(second)[0]

    assert overlaps_by_one_row, (
        "Offset 2 did not begin at offset 1's second row, so V1 does not "
        "share V2's row-cursor paging"
    )


def test_no_v1_twin_of_the_v2_transactions_path_exists(
    sandbox_raw_get: RawGet,
    sandbox_portfolio_id: str,
    sandbox_cash_account_id: str,
) -> None:
    """``/account/{accountNumber}/transactions`` is a V2-only shape.

    The V1 deprecation finding turns on this: the deprecation is a
    version-to-version migration, not a path divergence within V1. A 404
    witnesses that directly, where reading the swagger only witnesses its
    silence.
    """
    response = sandbox_raw_get(
        _V1_TWIN_PATH.format(
            portfolio_id=sandbox_portfolio_id,
            account_number=sandbox_cash_account_id,
        )
    )

    assert response.status_code == 404


def test_v1_sort_columns_takes_the_enum_vocabulary_not_bruno_camel_case(
    sandbox_client: SmartbrokerClient,
    sandbox_portfolio_id: str,
    sandbox_cash_account_id: str,
) -> None:
    """V1 differs from V2 in the parameter *name* only, not its vocabulary.

    The vendor's Bruno request sends ``sortColumns=bookingDate``. That
    value is indistinguishable from an unsorted call and from outright
    garbage — the server honours the ``TransactionSortField`` member
    spelling, exactly as V2's ``sortFields`` does. An SDK following Bruno
    here would emit a parameter that silently does nothing.
    """
    unsorted = _v1_sorted(
        sandbox_client, sandbox_portfolio_id, sandbox_cash_account_id, columns=None
    )
    camel_case = _v1_sorted(
        sandbox_client,
        sandbox_portfolio_id,
        sandbox_cash_account_id,
        columns=["bookingDate"],
    )
    garbage = _v1_sorted(
        sandbox_client,
        sandbox_portfolio_id,
        sandbox_cash_account_id,
        columns=["NOT_A_COLUMN"],
    )
    enum_member = _v1_sorted(
        sandbox_client,
        sandbox_portfolio_id,
        sandbox_cash_account_id,
        columns=["BOOKING_DATE"],
    )

    assert _booking_dates(camel_case) == _booking_dates(unsorted)
    assert _booking_dates(garbage) == _booking_dates(unsorted)
    assert _booking_dates(enum_member) != _booking_dates(unsorted)


def _v1_page(
    client: SmartbrokerClient,
    portfolio_id: str,
    account_number: str,
    *,
    page_offset: int,
) -> AccountTransactions:
    with v1_deprecation_muted():
        return client.account_transactions.get_account_transactions(
            portfolio_id,
            account_id=account_number,
            filters=AccountTransactionListFilters(
                paging=Paging(page_offset=page_offset, page_size=2),
                sort_columns=["BOOKING_DATE"],
                sort_direction=SortDirection.ASC,
            ),
        )


def _v1_sorted(
    client: SmartbrokerClient,
    portfolio_id: str,
    account_number: str,
    *,
    columns: list[str] | None,
) -> AccountTransactions:
    with v1_deprecation_muted():
        return client.account_transactions.get_account_transactions(
            portfolio_id,
            account_id=account_number,
            filters=AccountTransactionListFilters(
                paging=Paging(page_offset=1, page_size=3),
                sort_columns=columns,
                sort_direction=SortDirection.ASC,
            ),
        )
