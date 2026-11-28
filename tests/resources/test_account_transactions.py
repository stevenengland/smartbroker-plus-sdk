"""Tests for the V1 account-transactions listing, asserted on the wire."""

from typing import Optional

import httpx
import pytest

from smartbroker_plus_sdk import (
    AccountTransactionListFilters,
    AccountTransactions,
    Paging,
    RestAccountTransaction,
    SortDirection,
)
from tests._recorded_requests import (
    query_of,
)
from tests._v1_deprecation import (
    v1_deprecation_muted,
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
_PATH = f"/b2b/api/v1/portfolios/{_PORTFOLIO}/accounttransactions/{_ACCOUNT}"

_INVALID_PATH_CASES = (
    ("", _ACCOUNT, "portfolio_id.*invalid characters"),
    ("P/1", _ACCOUNT, "portfolio_id.*invalid characters"),
    ("P 1", _ACCOUNT, "portfolio_id.*invalid characters"),
    ("../admin", _ACCOUNT, "portfolio_id.*invalid characters"),
    (_PORTFOLIO, "", "account_id.*invalid characters"),
    (_PORTFOLIO, "ACC/42", "account_id.*invalid characters"),
    (_PORTFOLIO, "ACC 42", "account_id.*invalid characters"),
    (_PORTFOLIO, "../evil", "account_id.*invalid characters"),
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
        "transactionId": "TX-001",
        "accountNumber": "ACC-123",
        "valueDate": "2024-01-15",
        "bookingDate": "2024-01-16",
        "transactionType": "BUY",
        "currencyShortCode": "EUR",
        "amount": "500.00",
    }


def _account_transactions_json() -> dict[str, object]:
    return {
        "accountTransactionList": [_transaction_json()],
        "totalRows": 1,
    }


class _SyncAdapter:
    def __init__(self) -> None:
        stub = sync_stub(_account_transactions_json())
        self.client = stub.client
        self.sent = stub.sent

    async def get_account_transactions(
        self,
        portfolio_id: str,
        account_id: str,
        filters: Optional[AccountTransactionListFilters] = None,
    ) -> AccountTransactions:
        with v1_deprecation_muted():
            return self.client.account_transactions.get_account_transactions(
                portfolio_id, account_id=account_id, filters=filters
            )


class _AsyncAdapter:
    def __init__(self) -> None:
        stub = async_stub(_account_transactions_json())
        self.client = stub.client
        self.sent = stub.sent

    async def get_account_transactions(
        self,
        portfolio_id: str,
        account_id: str,
        filters: Optional[AccountTransactionListFilters] = None,
    ) -> AccountTransactions:
        with v1_deprecation_muted():
            return await self.client.account_transactions.get_account_transactions(
                portfolio_id, account_id=account_id, filters=filters
            )


def _only(sent: list[httpx.Request]) -> httpx.Request:
    assert len(sent) == 1
    return sent[0]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "make_adapter",
    [_SyncAdapter, _AsyncAdapter],
    ids=["sync", "async"],
)
class TestAccountTransactions:
    """Both clients send and parse the V1 listing identically."""

    async def test_sends_an_unfiltered_get_to_the_v1_path(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()

        await adapter.get_account_transactions(_PORTFOLIO, _ACCOUNT)

        request = _only(adapter.sent)
        assert request.method == "GET"
        assert request.url.path == _PATH
        assert query_of(request) == {}
        assert request.headers["Authorization"] == default_headers()["Authorization"]

    async def test_returns_typed_model(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()
        result = await adapter.get_account_transactions(_PORTFOLIO, _ACCOUNT)

        assert isinstance(result, AccountTransactions)
        assert len(result.account_transaction_list) == 1
        assert isinstance(result.account_transaction_list[0], RestAccountTransaction)
        assert result.account_transaction_list[0].transaction_id == "TX-001"
        assert result.total_rows == 1

    async def test_sends_paging_and_sorting_in_the_query(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()
        filters = AccountTransactionListFilters(
            paging=Paging(page_offset=1, page_size=10),
            sort_direction=SortDirection.DESC,
            sort_columns=["bookingDate"],
        )

        await adapter.get_account_transactions(_PORTFOLIO, _ACCOUNT, filters=filters)

        assert query_of(_only(adapter.sent)) == {
            "pageOffset": ["1"],
            "pageSize": ["10"],
            "sortDirection": ["DESC"],
            "sortColumns": ["bookingDate"],
        }

    async def test_paging_is_sent_as_a_pair(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()
        filters = AccountTransactionListFilters(paging=Paging(page_offset=5))

        await adapter.get_account_transactions(_PORTFOLIO, _ACCOUNT, filters=filters)

        query = query_of(_only(adapter.sent))
        assert query["pageOffset"] == ["5"]
        assert "pageSize" in query

    async def test_default_filters_send_the_first_row(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()

        await adapter.get_account_transactions(
            _PORTFOLIO, _ACCOUNT, filters=AccountTransactionListFilters()
        )

        assert query_of(_only(adapter.sent))["pageOffset"] == ["1"]

    @pytest.mark.parametrize(
        ("portfolio_id", "account_id", "match_pattern"),
        _INVALID_PATH_CASES,
        ids=_INVALID_PATH_IDS,
    )
    async def test_rejects_invalid_path_segments_before_sending(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
        portfolio_id: str,
        account_id: str,
        match_pattern: str,
    ) -> None:
        adapter = make_adapter()

        with pytest.raises(ValueError, match=match_pattern):
            await adapter.get_account_transactions(portfolio_id, account_id)

        assert adapter.sent == []


def test_page_offset_zero_raises() -> None:
    with pytest.raises(ValueError, match="page_offset"):
        AccountTransactionListFilters(paging=Paging(page_offset=0))
