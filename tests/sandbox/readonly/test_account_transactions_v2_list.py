"""Readonly sandbox: V2 account transactions list — reconnaissance probe.

This probe issues the path through the shared ``sandbox_raw_get`` transport,
exactly as the order-by-internal-id probe does, so it characterises the
endpoint independently of what the SDK happens to send — the SDK's own V2
surface is exercised in ``test_account_transactions_v2_sdk.py``. It exists
so the findings recorded in
``docs/api_official/documentation_issues.md`` can be re-verified against
the live sandbox without a manual capture, and so a vendor change to any
*confirmed* parameter surfaces as a failure rather than as a silently
wrong SDK contract.

Every parameter the recorded findings assign a status carries a case
here, including the ones whose status is *accepted* or *inconclusive* —
a probe that pins "indistinguishable" is what stops a later reader
promoting the parameter to confirmed without new evidence.
"""

from __future__ import annotations

from typing import Any, Callable

import httpx
import pytest

from smartbroker_plus_sdk import SmartbrokerClient
from tests.sandbox._raw_probe import (  # private-import-allow: test-suite-internal helper
    RawGet,
    describe,
)

_PAGE_SIZE = 5
_PATH = "/b2b/api/v2/portfolios/{portfolio_id}/account/{account_number}/transactions"

TransactionsGet = Callable[..., httpx.Response]


def _transactions_path(portfolio_id: str, account_number: str) -> str:
    return _PATH.format(portfolio_id=portfolio_id, account_number=account_number)


def _transaction_ids(page: dict[str, Any]) -> list[str]:
    return [row["internalTransactionId"] for row in page["accountTransactionList"]]


@pytest.fixture
def transactions_get(
    sandbox_raw_get: RawGet,
    sandbox_portfolio_id: str,
    sandbox_cash_account_id: str,
) -> TransactionsGet:
    """Return a callable issuing the V2 transactions GET with given params."""
    path = _transactions_path(sandbox_portfolio_id, sandbox_cash_account_id)

    def _get(**params: str | int) -> httpx.Response:
        return sandbox_raw_get(path, **params)

    return _get


def test_v2_transactions_list_is_reachable_on_the_cash_account(
    transactions_get: TransactionsGet,
) -> None:
    response = transactions_get(pageOffset=1, pageSize=_PAGE_SIZE)

    assert response.status_code == 200, (
        f"V2 account transactions did not return 200 ({describe(response)}). "
        "The path segment is the cash settlement account number; the "
        "securities account number yields 400."
    )
    body = response.json()
    assert "accountTransactionList" in body
    assert "totalRows" in body


def test_the_path_segment_is_the_cash_account_not_the_securities_account(
    sandbox_raw_get: RawGet,
    sandbox_portfolio_id: str,
    sandbox_cash_account_id: str,
    sandbox_security_account_id: str,
) -> None:
    """Both endpoints spell the segment ``accountNumber``; only one value works.

    The SDK calls the V1 equivalent's parameter ``account_id``, which
    invites the securities account. It is the cash settlement account —
    surfaced identically by ``CustomerProfileAccountNumbers.account_number``
    and ``Portfolio.accounts[].account_id`` — that resolves. Compares the
    identifiers to each other only; no value is asserted or logged.
    """
    cash = sandbox_raw_get(
        _transactions_path(sandbox_portfolio_id, sandbox_cash_account_id)
    )
    securities = sandbox_raw_get(
        _transactions_path(sandbox_portfolio_id, sandbox_security_account_id)
    )

    accounts_are_distinct = sandbox_cash_account_id != sandbox_security_account_id

    assert accounts_are_distinct, (
        "The cash and securities account fixtures resolved to the same "
        "value, so this comparison proves nothing"
    )
    assert cash.status_code == 200
    assert securities.status_code == 400


def test_the_cash_account_is_the_same_value_the_portfolio_reports(
    sandbox_client: SmartbrokerClient,
    sandbox_portfolio_id: str,
    sandbox_cash_account_id: str,
) -> None:
    """``profile.account_number`` and ``Portfolio.accounts[].account_id`` agree.

    The two SDK surfaces are equivalent sources for the V2 path segment,
    so the implementing slice may take either. Asserts the relationship,
    never the value.
    """
    portfolios = [
        portfolio
        for portfolio in sandbox_client.portfolios.get_portfolios()
        if portfolio.id == sandbox_portfolio_id
    ]
    if not portfolios:
        pytest.skip("Configured sandbox portfolio not present in the portfolio list")

    account_ids = [account.account_id for account in portfolios[0].accounts]

    profile_value_is_among_the_portfolio_accounts = (
        sandbox_cash_account_id in account_ids
    )

    assert profile_value_is_among_the_portfolio_accounts, (
        "The profile's account number is not among the portfolio's account "
        "ids, so the two SDK surfaces are not equivalent sources for the "
        "V2 path segment"
    )


def test_total_rows_counts_the_whole_result_set_not_the_page(
    transactions_get: TransactionsGet,
) -> None:
    """``totalRows`` must survive paging, or #630's exhaustion loop stops early."""
    body = transactions_get(pageOffset=1, pageSize=_PAGE_SIZE).json()

    assert len(body["accountTransactionList"]) <= _PAGE_SIZE
    assert body["totalRows"] > _PAGE_SIZE


def test_total_rows_is_stable_across_offsets(
    transactions_get: TransactionsGet,
) -> None:
    """The count describes the result set, so paging through must not move it."""
    first = transactions_get(pageOffset=1, pageSize=_PAGE_SIZE).json()
    later = transactions_get(pageOffset=1 + _PAGE_SIZE, pageSize=_PAGE_SIZE).json()

    assert first["totalRows"] == later["totalRows"]


def test_sort_fields_is_the_parameter_the_server_honours(
    transactions_get: TransactionsGet,
) -> None:
    """``sortFields`` (Bruno) sorts; Swagger's ``sortColumns`` is ignored."""
    ascending = transactions_get(
        sortFields="BOOKING_DATE",
        sortDirection="asc",
        pageOffset=1,
        pageSize=_PAGE_SIZE,
    ).json()
    descending = transactions_get(
        sortFields="BOOKING_DATE",
        sortDirection="desc",
        pageOffset=1,
        pageSize=_PAGE_SIZE,
    ).json()

    first_ascending = ascending["accountTransactionList"][0]["bookingDate"]
    first_descending = descending["accountTransactionList"][0]["bookingDate"]
    assert first_ascending < first_descending


def test_an_unknown_sort_field_is_rejected(transactions_get: TransactionsGet) -> None:
    """A 400 proves the server parses ``sortFields`` as the typed enum."""
    response = transactions_get(sortFields="NOT_A_SORT_FIELD")

    assert response.status_code == 400


def test_the_declared_sort_field_maximum_is_not_enforced(
    transactions_get: TransactionsGet,
) -> None:
    """Swagger declares ``maxItems: 3``; a fourth value is accepted anyway.

    Recorded so the SDK's own three-field limit is understood as respecting
    the declared contract rather than as mirroring a server check — the
    server does not make one.
    """
    response = transactions_get(
        sortFields="BOOKING_DATE,VALUE_DATE,TRANSACTION_TYPE,BOOKING_DATE",
        sortDirection="asc",
        pageOffset=1,
        pageSize=_PAGE_SIZE,
    )

    assert response.status_code == 200


def test_sort_columns_is_accepted_but_never_applied(
    transactions_get: TransactionsGet,
) -> None:
    """Swagger names ``sortColumns``; the server neither parses nor honours it."""
    unknown_value = transactions_get(sortColumns="NOT_A_SORT_FIELD")
    sorted_by_columns = transactions_get(
        sortColumns="VALUE_DATE", sortDirection="asc", pageOffset=1, pageSize=_PAGE_SIZE
    ).json()
    unsorted = transactions_get(pageOffset=1, pageSize=_PAGE_SIZE).json()

    assert unknown_value.status_code == 200
    assert sorted_by_columns["accountTransactionList"] == (
        unsorted["accountTransactionList"]
    )


def test_the_date_window_filters_the_result_set(
    transactions_get: TransactionsGet,
) -> None:
    narrow = transactions_get(dateFrom="2026-08-01", dateTo="2026-08-13").json()
    wide = transactions_get(dateFrom="2000-01-01", dateTo="2030-01-01").json()

    assert narrow["totalRows"] < wide["totalRows"]


def test_each_date_bound_filters_on_its_own(
    transactions_get: TransactionsGet,
) -> None:
    """Neither bound needs the other, so the SDK may expose them separately.

    Sending them only as a pair would leave the two parameters confirmed
    jointly and nothing more — an SDK that emitted one alone would be
    relying on evidence this probe would not have gathered.
    """
    unbounded = transactions_get().json()
    from_only = transactions_get(dateFrom="2026-08-01").json()
    to_only = transactions_get(dateTo="2026-08-01").json()

    assert from_only["totalRows"] < unbounded["totalRows"]
    assert to_only["totalRows"] < unbounded["totalRows"]


def test_date_mode_selects_which_date_the_window_applies_to(
    transactions_get: TransactionsGet,
) -> None:
    by_booking = transactions_get(
        dateMode="BOOKING_DATE", dateFrom="2026-08-01", dateTo="2026-08-13"
    ).json()
    by_value = transactions_get(
        dateMode="VALUE_DATE", dateFrom="2026-08-01", dateTo="2026-08-13"
    ).json()

    assert by_booking["totalRows"] != by_value["totalRows"]


def test_an_unknown_date_mode_is_rejected(transactions_get: TransactionsGet) -> None:
    """A 400 proves ``dateMode`` is parsed as the typed enum, not ignored."""
    response = transactions_get(dateMode="NOT_A_DATE_MODE")

    assert response.status_code == 400


def test_excluding_executed_transactions_empties_the_result_set(
    transactions_get: TransactionsGet,
) -> None:
    """The sandbox holds executed transactions only — hence no open-side assertion."""
    without_executed = transactions_get(
        showExecutedTransactions="false", showOpenTransactions="false"
    ).json()
    with_executed = transactions_get(showExecutedTransactions="true").json()

    assert without_executed["totalRows"] == 0
    assert with_executed["totalRows"] > 0


def test_show_open_transactions_cannot_be_told_apart_on_this_account(
    transactions_get: TransactionsGet,
) -> None:
    """Pins the *inconclusive* status rather than leaving it unwitnessed.

    The account holds no open transactions, so both values answer 200 and
    both return an empty set once executed transactions are excluded. The
    parameter is therefore accepted and nothing more; should the sandbox
    ever gain an open transaction this test fails, which is the signal to
    re-open the finding rather than to keep trusting it.
    """
    open_included = transactions_get(
        showExecutedTransactions="false", showOpenTransactions="true"
    )
    open_excluded = transactions_get(
        showExecutedTransactions="false", showOpenTransactions="false"
    )

    assert open_included.status_code == 200
    assert open_excluded.status_code == 200
    assert open_included.json()["totalRows"] == open_excluded.json()["totalRows"] == 0


def test_the_declared_paging_ceilings_are_enforced(
    transactions_get: TransactionsGet,
) -> None:
    """Swagger's ``pageSize`` 1..999 / ``pageOffset`` 1..9999 maxima are real."""
    assert transactions_get(pageOffset=1, pageSize=999).status_code == 200
    assert transactions_get(pageOffset=1, pageSize=1000).status_code == 400
    assert transactions_get(pageOffset=9999, pageSize=5).status_code == 200
    assert transactions_get(pageOffset=10000, pageSize=5).status_code == 400


def test_the_declared_paging_minima_are_not_enforced(
    transactions_get: TransactionsGet,
) -> None:
    """Below the declared range the server answers 200, so the SDK must validate.

    ``pageSize`` at or below zero returns an empty list instead of a 400,
    and ``pageOffset=0`` returns the same rows as offset 1 — a caller that
    trusted the server to reject an out-of-range value would silently read
    nothing, or re-read the first page.
    """
    empty_page = transactions_get(pageOffset=1, pageSize=0).json()
    negative_page = transactions_get(pageOffset=1, pageSize=-1).json()
    from_zero = transactions_get(
        sortFields="BOOKING_DATE", sortDirection="asc", pageOffset=0, pageSize=2
    ).json()
    from_one = transactions_get(
        sortFields="BOOKING_DATE", sortDirection="asc", pageOffset=1, pageSize=2
    ).json()

    assert empty_page["accountTransactionList"] == []
    assert negative_page["accountTransactionList"] == []
    offset_zero_matches_offset_one = _transaction_ids(from_zero) == _transaction_ids(
        from_one
    )

    assert (
        offset_zero_matches_offset_one
    ), "pageOffset=0 returned different rows than offset 1, so it is validated"


def test_the_paging_parameters_must_be_supplied_together(
    transactions_get: TransactionsGet,
) -> None:
    """Swagger marks both optional; the server rejects either one alone.

    An SDK ``Paging`` value object that serializes a page size without an
    offset — or the reverse — turns a valid call into a 400.
    """
    assert transactions_get(pageSize=_PAGE_SIZE).status_code == 400
    assert transactions_get(pageOffset=1).status_code == 400
    assert transactions_get(pageOffset=1, pageSize=_PAGE_SIZE).status_code == 200
    assert transactions_get().status_code == 200


def test_omitting_paging_returns_the_whole_result_set(
    transactions_get: TransactionsGet,
) -> None:
    """There is no implicit page: an unpaged call returns every row.

    The unpaged response is therefore the reference the exhaustion loop
    planned for #630 is measured against, and a caller that forgot paging
    pays for the whole set rather than receiving a truncated first page.
    """
    unpaged = transactions_get().json()

    assert len(unpaged["accountTransactionList"]) == unpaged["totalRows"]
    assert unpaged["totalRows"] > _PAGE_SIZE


def test_page_offset_counts_rows_not_pages(transactions_get: TransactionsGet) -> None:
    """Consecutive offsets overlap: the offset is a 1-based *row* cursor.

    An SDK paginator that treated it as a page number would skip rows;
    one that steps by 1 would re-read them. The exhaustion helper must
    advance by ``pageSize``.
    """
    first = transactions_get(
        sortFields="BOOKING_DATE", sortDirection="asc", pageOffset=1, pageSize=2
    ).json()
    second = transactions_get(
        sortFields="BOOKING_DATE", sortDirection="asc", pageOffset=2, pageSize=2
    ).json()

    overlaps_by_one_row = _transaction_ids(first)[1] == _transaction_ids(second)[0]

    assert overlaps_by_one_row, (
        "Offset 2 did not begin at offset 1's second row, so pageOffset is "
        "not a row cursor here"
    )
