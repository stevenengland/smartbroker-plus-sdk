"""Tests for the AccountTransactions resource."""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

import inspect

import pytest
from mockito import verify

from smartbroker_plus_sdk import (
    AccountTransactionListFilters,
    AccountTransactions,
    Paging,
    RestAccountTransaction,
    SortDirection,
)
from tests._v1_deprecation import (  # private-import-allow: test-suite-internal helper
    v1_deprecation_muted,
)
from tests.resources._account_transactions_stubs import (  # private-import-allow: test-suite-internal helper
    async_stub,
    sync_stub,
)
from tests.resources._stub_credentials import (  # private-import-allow: test-suite-internal helper
    default_headers,
)

_PORTFOLIO = "P-1"
_ACCOUNT = "ACC-42"
_PATH = f"/b2b/api/v1/portfolios/{_PORTFOLIO}/accounttransactions/{_ACCOUNT}"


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
        self.resource = stub.resource
        self.raw_client = stub.raw_client

    async def get_account_transactions(
        self,
        portfolio_id: str,
        account_id: str,
        filters: AccountTransactionListFilters | None = None,
    ) -> AccountTransactions:
        with v1_deprecation_muted():
            return self.resource.get_account_transactions(
                portfolio_id, account_id=account_id, filters=filters
            )


class _AsyncAdapter:
    def __init__(self) -> None:
        stub = async_stub(_account_transactions_json())
        self.resource = stub.resource
        self.raw_client = stub.raw_client

    async def get_account_transactions(
        self,
        portfolio_id: str,
        account_id: str,
        filters: AccountTransactionListFilters | None = None,
    ) -> AccountTransactions:
        with v1_deprecation_muted():
            return await self.resource.get_account_transactions(
                portfolio_id, account_id=account_id, filters=filters
            )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "make_adapter",
    [_SyncAdapter, _AsyncAdapter],
    ids=["sync", "async"],
)
class TestAccountTransactions:
    """Sync and async AccountTransactions resource calls transport correctly."""

    async def test_dispatches_to_correct_path(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()
        await adapter.get_account_transactions(_PORTFOLIO, _ACCOUNT)

        verify(adapter.raw_client).request(
            "GET",
            _PATH,
            headers=default_headers(),
            json=None,
            params=None,
        )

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

    async def test_passes_pagination_params(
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

        verify(adapter.raw_client).request(
            "GET",
            _PATH,
            headers=default_headers(),
            json=None,
            params={
                "pageOffset": "1",
                "pageSize": "10",
                "sortDirection": "DESC",
                "sortColumns": ["bookingDate"],
            },
        )


def test_get_account_transactions_is_coroutine() -> None:
    resource = async_stub(_account_transactions_json()).resource

    assert inspect.iscoroutinefunction(resource.get_account_transactions)
