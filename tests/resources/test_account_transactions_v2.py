"""Tests for the V2 account-transactions listing, asserted on the wire.

Runs the same cases against both clients, so a hand-edited sync twin that had
drifted from its async source would fail here rather than in production.
"""

import inspect
from datetime import date
from typing import Optional

import httpx
import pytest

from smartbroker_plus_sdk import (
    AccountTransactionListFilters,
    AccountTransactionsV2,
    AccountTransactionV2ListFilters,
    Paging,
    SortDirection,
    TransactionDateMode,
    TransactionSortField,
    TransactionState,
)
from tests._recorded_requests import (
    query_of,
)
from tests._wire_shapes import (
    JsonObject,
)
from tests.resources._account_transactions_stubs import (
    async_stub,
    sync_stub,
)
from tests.resources._stub_credentials import (
    default_headers,
)

_PORTFOLIO = "P-1"
_ACCOUNT = "ACC-42"
_PATH = f"/b2b/api/v2/portfolios/{_PORTFOLIO}/account/{_ACCOUNT}/transactions"

_INVALID_PATH_CASES = (
    ("", _ACCOUNT, "portfolio_id.*invalid characters"),
    ("P/1", _ACCOUNT, "portfolio_id.*invalid characters"),
    ("P 1", _ACCOUNT, "portfolio_id.*invalid characters"),
    ("../admin", _ACCOUNT, "portfolio_id.*invalid characters"),
    (_PORTFOLIO, "", "account_number.*invalid characters"),
    (_PORTFOLIO, "ACC/42", "account_number.*invalid characters"),
    (_PORTFOLIO, "ACC 42", "account_number.*invalid characters"),
    (_PORTFOLIO, "../evil", "account_number.*invalid characters"),
)
_INVALID_PATH_IDS = (
    "empty-portfolio",
    "slash-portfolio",
    "space-portfolio",
    "traversal-portfolio",
    "empty-account",
    "slash-account",
    "space-account",
    "traversal-account",
)


def _transaction_json() -> dict[str, object]:
    return {
        "internalTransactionId": "1868042",
        "valueDate": "2026-04-28",
        "bookingDate": "2026-04-28",
        "transactionType": "SEPACREDITENTRY",
        "transactionState": "CONFIRMED",
        "amount": 1500.0,
        "cancellable": False,
        "accountDetails": {
            "accountCurrency": "EUR",
            "accountNumber": "<ACCOUNT_NUMBER>",
        },
    }


def _account_transactions_json() -> dict[str, object]:
    return {
        "accountTransactionList": [_transaction_json()],
        "totalRows": 669,
    }


class _SyncAdapter:
    def __init__(self) -> None:
        stub = sync_stub(_account_transactions_json())
        self.client = stub.client
        self.sent = stub.sent

    async def get_account_transactions_v2(
        self,
        portfolio_id: str,
        account_number: str,
        filters: Optional[AccountTransactionV2ListFilters] = None,
    ) -> AccountTransactionsV2:
        return self.client.account_transactions.get_account_transactions_v2(
            portfolio_id, account_number=account_number, filters=filters
        )


class _AsyncAdapter:
    def __init__(self) -> None:
        stub = async_stub(_account_transactions_json())
        self.client = stub.client
        self.sent = stub.sent

    async def get_account_transactions_v2(
        self,
        portfolio_id: str,
        account_number: str,
        filters: Optional[AccountTransactionV2ListFilters] = None,
    ) -> AccountTransactionsV2:
        return await self.client.account_transactions.get_account_transactions_v2(
            portfolio_id, account_number=account_number, filters=filters
        )


_Adapter = type[_SyncAdapter] | type[_AsyncAdapter]


def _only(sent: list[httpx.Request]) -> httpx.Request:
    assert len(sent) == 1
    return sent[0]


async def _query_for(
    make_adapter: _Adapter,
    filters: AccountTransactionV2ListFilters,
) -> dict[str, list[str]]:
    adapter = make_adapter()
    await adapter.get_account_transactions_v2(_PORTFOLIO, _ACCOUNT, filters=filters)
    return query_of(_only(adapter.sent))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "make_adapter",
    [_SyncAdapter, _AsyncAdapter],
    ids=["sync", "async"],
)
class TestAccountTransactionsV2:
    """Both clients send and parse the V2 listing identically."""

    async def test_sends_an_unfiltered_get_to_the_v2_path_only(
        self,
        make_adapter: _Adapter,
    ) -> None:
        adapter = make_adapter()

        await adapter.get_account_transactions_v2(_PORTFOLIO, _ACCOUNT)

        request = _only(adapter.sent)
        assert request.method == "GET"
        assert request.url.path == _PATH
        assert query_of(request) == {}
        assert request.headers["Authorization"] == default_headers()["Authorization"]

    async def test_returns_the_typed_v2_model(
        self,
        make_adapter: _Adapter,
    ) -> None:
        adapter = make_adapter()

        result = await adapter.get_account_transactions_v2(_PORTFOLIO, _ACCOUNT)

        assert isinstance(result, AccountTransactionsV2)
        assert result.total_rows == 669
        first = result.account_transaction_list[0]
        assert first.internal_transaction_id == "1868042"
        assert first.transaction_state is TransactionState.CONFIRMED
        assert first.account_details is not None
        assert first.account_details.account_currency == "EUR"

    @pytest.mark.parametrize(
        "direction", [SortDirection.ASC, SortDirection.DESC], ids=["asc", "desc"]
    )
    async def test_serialises_paging_and_the_bruno_sort_vocabulary(
        self,
        make_adapter: _Adapter,
        direction: SortDirection,
    ) -> None:
        filters = AccountTransactionV2ListFilters(
            paging=Paging(page_offset=1, page_size=5),
            sort_direction=direction,
            sort_fields=[TransactionSortField.BOOKING_DATE],
        )

        assert await _query_for(make_adapter, filters) == {
            "pageOffset": ["1"],
            "pageSize": ["5"],
            "sortDirection": [direction.value],
            "sortFields": ["BOOKING_DATE"],
        }

    async def test_serialises_the_confirmed_filter_surface(
        self,
        make_adapter: _Adapter,
    ) -> None:
        """Both clients reach the wire with the same ISO date window, mode and flag."""
        filters = AccountTransactionV2ListFilters(
            date_from=date(2026, 8, 1),
            date_to=date(2026, 8, 13),
            date_mode=TransactionDateMode.VALUE_DATE,
            show_executed_transactions=False,
        )

        assert await _query_for(make_adapter, filters) == {
            "pageOffset": ["1"],
            "pageSize": ["20"],
            "dateFrom": ["2026-08-01"],
            "dateTo": ["2026-08-13"],
            "dateMode": ["VALUE_DATE"],
            "showExecutedTransactions": ["false"],
        }

    @pytest.mark.parametrize(
        ("portfolio_id", "account_number", "match_pattern"),
        _INVALID_PATH_CASES,
        ids=_INVALID_PATH_IDS,
    )
    async def test_rejects_invalid_path_segments_before_sending(
        self,
        make_adapter: _Adapter,
        portfolio_id: str,
        account_number: str,
        match_pattern: str,
    ) -> None:
        adapter = make_adapter()

        with pytest.raises(ValueError, match=match_pattern):
            await adapter.get_account_transactions_v2(portfolio_id, account_number)

        assert adapter.sent == []


def test_the_sync_client_method_is_not_a_coroutine() -> None:
    client = sync_stub(_account_transactions_json()).client

    assert not inspect.iscoroutinefunction(
        client.account_transactions.get_account_transactions_v2
    )


def _sync_query(filters: AccountTransactionV2ListFilters) -> dict[str, list[str]]:
    client, sent = sync_stub(_account_transactions_json())
    client.account_transactions.get_account_transactions_v2(
        _PORTFOLIO, _ACCOUNT, filters=filters
    )
    return query_of(_only(sent))


class TestTheV2QueryVocabulary:
    """The query string carries the Bruno-witnessed parameter names and values."""

    def test_the_sort_parameter_is_never_spelled_the_swagger_way(self) -> None:
        """Swagger says ``sortColumns``; the server ignores it and honours Bruno's name.

        See docs/api_official/documentation_issues.md — a request that sent the
        declared name would come back unsorted with a 200, which is the failure
        mode this pins.
        """
        query = _sync_query(
            AccountTransactionV2ListFilters(
                sort_fields=[TransactionSortField.VALUE_DATE]
            )
        )

        assert "sortColumns" not in query
        assert query["sortFields"] == ["VALUE_DATE"]

    def test_all_three_sort_fields_serialise_in_order(self) -> None:
        query = _sync_query(
            AccountTransactionV2ListFilters(
                sort_fields=[
                    TransactionSortField.BOOKING_DATE,
                    TransactionSortField.VALUE_DATE,
                    TransactionSortField.TRANSACTION_TYPE,
                ]
            )
        )

        assert query["sortFields"] == [
            "BOOKING_DATE",
            "VALUE_DATE",
            "TRANSACTION_TYPE",
        ]

    def test_each_date_bound_serialises_without_the_other(self) -> None:
        """The server filters on either bound alone, so neither may imply the other."""
        from_only = _sync_query(
            AccountTransactionV2ListFilters(date_from=date(2026, 8, 1))
        )
        to_only = _sync_query(AccountTransactionV2ListFilters(date_to=date(2026, 8, 1)))

        assert from_only["dateFrom"] == ["2026-08-01"]
        assert "dateTo" not in from_only
        assert to_only["dateTo"] == ["2026-08-01"]
        assert "dateFrom" not in to_only

    @pytest.mark.parametrize(
        ("flag", "wire_value"), [(True, "true"), (False, "false")], ids=str
    )
    def test_the_executed_transactions_flag_is_sent_either_way(
        self,
        flag: bool,
        wire_value: str,
    ) -> None:
        """The server default is ``true``, so a dropped ``false`` inverts the filter.

        A truthiness-based query builder omits it and the caller silently gets
        every executed transaction back — the failure the ``False`` case pins.
        """
        query = _sync_query(
            AccountTransactionV2ListFilters(show_executed_transactions=flag)
        )

        assert query["showExecutedTransactions"] == [wire_value]

    def test_omitting_the_filters_leaves_the_server_defaults_standing(self) -> None:
        """Every filter the caller does not set is absent from the query string.

        ``dateMode`` and ``showExecutedTransactions`` both carry a server-side
        default; sending the SDK's idea of it unasked would silently pin a
        default the vendor is free to change.
        """
        query = _sync_query(AccountTransactionV2ListFilters())

        omitted = {
            "dateFrom",
            "dateTo",
            "dateMode",
            "showExecutedTransactions",
            "showOpenTransactions",
        }
        assert omitted.isdisjoint(query)

    def test_paging_is_sent_as_a_pair(self) -> None:
        """The server rejects either paging parameter sent without the other."""
        query = _sync_query(
            AccountTransactionV2ListFilters(paging=Paging(page_offset=6))
        )

        assert query["pageOffset"] == ["6"]
        assert "pageSize" in query

    def test_the_unconfirmed_open_transactions_flag_is_not_on_the_surface(self) -> None:
        """The spike could only witness it accepted, so it is deliberately absent.

        See the Parameter status table in
        docs/api_official/documentation_issues.md.
        """
        assert not hasattr(AccountTransactionV2ListFilters(), "show_open_transactions")


class TestAccountTransactionV2ListFiltersBounds:
    """Swagger declares the V2 ceilings; the server enforces only some of them.

    The maxima are real (``pageSize`` 1001 and ``pageOffset`` 10000 both answer
    400), the minima are not (``pageSize=0`` answers 200 with an empty list),
    and ``maxItems: 3`` on the sort fields is declared but unenforced. All
    three are validated here on the declared values, so a caller learns about
    an out-of-range page locally instead of silently reading nothing.
    """

    def test_the_declared_page_offset_maximum_is_accepted(self) -> None:
        filters = AccountTransactionV2ListFilters(paging=Paging(page_offset=9999))

        assert filters.paging.page_offset == 9999

    def test_beyond_the_declared_page_offset_maximum_raises(self) -> None:
        with pytest.raises(ValueError, match="page_offset"):
            AccountTransactionV2ListFilters(paging=Paging(page_offset=10000))

    def test_the_declared_page_size_maximum_is_accepted(self) -> None:
        filters = AccountTransactionV2ListFilters(paging=Paging(page_size=999))

        assert filters.paging.page_size == 999

    def test_beyond_the_declared_page_size_maximum_raises(self) -> None:
        with pytest.raises(ValueError, match="page_size"):
            AccountTransactionV2ListFilters(paging=Paging(page_size=1000))

    def test_the_shared_paging_object_is_not_tightened(self) -> None:
        """Only the V2 filters carry the ceiling — other resources page higher."""
        beyond_v2 = Paging(page_offset=10000, page_size=1000)

        assert beyond_v2.page_offset == 10000
        assert beyond_v2.page_size == 1000

    def test_the_declared_sort_field_maximum_is_accepted(self) -> None:
        filters = AccountTransactionV2ListFilters(
            sort_fields=[
                TransactionSortField.BOOKING_DATE,
                TransactionSortField.VALUE_DATE,
                TransactionSortField.TRANSACTION_TYPE,
            ]
        )

        assert filters.sort_fields is not None
        assert len(filters.sort_fields) == 3

    def test_a_fourth_sort_field_raises(self) -> None:
        with pytest.raises(ValueError, match="sort_fields"):
            AccountTransactionV2ListFilters(
                sort_fields=[
                    TransactionSortField.BOOKING_DATE,
                    TransactionSortField.VALUE_DATE,
                    TransactionSortField.TRANSACTION_TYPE,
                    TransactionSortField.BOOKING_DATE,
                ]
            )

    def test_the_two_filter_types_do_not_share_a_sort_parameter(self) -> None:
        """Each version keeps its own sort field: V1 ``sort_columns``, V2 ``sort_fields``."""
        assert not hasattr(AccountTransactionV2ListFilters(), "sort_columns")
        assert not hasattr(AccountTransactionListFilters(), "sort_fields")


_CEILING_PAGE_SIZE = 999
_LAST_PAGEABLE_OFFSET = 9991


def _full_page() -> JsonObject:
    row: JsonObject = {"internalTransactionId": "T", "amount": 1.0}
    return {"accountTransactionList": [row for _ in range(_CEILING_PAGE_SIZE)]}


def test_a_walk_cannot_page_past_the_declared_offset_ceiling() -> None:
    """A listing filling every pageable offset raises instead of ending silently.

    The next generated offset would exceed the ceiling swagger declares for V2,
    so the walk stops before sending it rather than report a completeness the
    vendor's paging ceiling leaves unknowable.
    """
    client, sent = sync_stub(_full_page())

    with pytest.raises(ValueError, match="page_offset"):
        list(
            client.account_transactions.iter_all_v2(
                _PORTFOLIO, _ACCOUNT, page_size=_CEILING_PAGE_SIZE
            )
        )

    assert query_of(sent[-1])["pageOffset"] == [str(_LAST_PAGEABLE_OFFSET)]
