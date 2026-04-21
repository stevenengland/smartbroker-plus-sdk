"""Tests for the AccountTransactions resource."""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

from typing import Callable, Optional, Union, cast

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_api import (
    AccountTransactionListFilters,
    AccountTransactions,
    RestAccountTransaction,
    SortDirection,
)
from smartbroker_plus_api._resources._account_transactions import (
    AccountTransactions as AccountTransactionsResource,
    AsyncAccountTransactions as AsyncAccountTransactionsResource,
)
from smartbroker_plus_api._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)
from smartbroker_plus_api._transport._auth_policy import (
    ApiKeyBearerPolicy,
    AsyncApiKeyBearerPolicy,
)
from tests.transport.conftest import async_future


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


def _make_response(json_body: object) -> httpx.Response:
    return httpx.Response(
        200,
        json=json_body,
        request=httpx.Request("GET", "http://test/"),
    )


def _default_headers() -> dict[str, str]:
    return {"Authorization": "Bearer tok", "X-API-KEY": "key"}


class _SyncAdapter:
    """Thin wrapper turning sync calls into awaitable results."""

    def __init__(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(...).thenReturn(
            _make_response(_account_transactions_json()),
        )
        self.resource = AccountTransactionsResource(
            HttpTransport(client=raw, auth=ApiKeyBearerPolicy("key", "tok")),
        )
        self.raw_client = raw

    async def get_account_transactions(
        self,
        portfolio_id: str,
        account_number: str,
        filters: Optional[AccountTransactionListFilters] = None,
    ) -> AccountTransactions:
        return self.resource.get_account_transactions(
            portfolio_id, account_number, filters=filters
        )


class _AsyncAdapter:
    """Thin wrapper preserving the async call path."""

    def __init__(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(
            async_future(_make_response(_account_transactions_json())),
        )
        self.resource = AsyncAccountTransactionsResource(
            AsyncHttpTransport(client=raw, auth=AsyncApiKeyBearerPolicy("key", "tok")),
        )
        self.raw_client = raw

    async def get_account_transactions(
        self,
        portfolio_id: str,
        account_number: str,
        filters: Optional[AccountTransactionListFilters] = None,
    ) -> AccountTransactions:
        return await self.resource.get_account_transactions(
            portfolio_id, account_number, filters=filters
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "make_adapter",
    [_SyncAdapter, _AsyncAdapter],
    ids=["sync", "async"],
)
class TestAccountTransactions:
    """Sync and async AccountTransactions resource calls transport correctly."""

    async def test_get_account_transactions_calls_correct_path(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()
        await adapter.get_account_transactions("P-1", "ACC-42")

        verify(adapter.raw_client).request(
            "GET",
            "/v1/portfolios/P-1/accounttransactions/ACC-42",
            headers=_default_headers(),
            json=None,
            params=None,
        )

    async def test_get_account_transactions_returns_typed_model(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()
        result = await adapter.get_account_transactions("P-1", "ACC-42")

        assert isinstance(result, AccountTransactions)
        assert len(result.account_transaction_list) == 1
        assert isinstance(result.account_transaction_list[0], RestAccountTransaction)
        assert result.account_transaction_list[0].transaction_id == "TX-001"
        assert result.total_rows == 1

    async def test_get_account_transactions_passes_pagination_params(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()
        filters = AccountTransactionListFilters(
            page_offset=0,
            page_size=10,
            sort_direction=SortDirection.DESC,
            sort_columns=["bookingDate"],
        )
        await adapter.get_account_transactions("P-1", "ACC-42", filters=filters)

        verify(adapter.raw_client).request(
            "GET",
            "/v1/portfolios/P-1/accounttransactions/ACC-42",
            headers=_default_headers(),
            json=None,
            params={
                "pageOffset": "0",
                "pageSize": "10",
                "sortDirection": "DESC",
                "sortColumns": ["bookingDate"],
            },
        )


def _make_sync_resource() -> AccountTransactionsResource:
    return AccountTransactionsResource(
        HttpTransport(client=mock(httpx.Client), auth=ApiKeyBearerPolicy("key", "tok")),
    )


def _make_async_resource() -> AsyncAccountTransactionsResource:
    return AsyncAccountTransactionsResource(
        AsyncHttpTransport(
            client=cast(httpx.AsyncClient, mock(httpx.AsyncClient)),
            auth=AsyncApiKeyBearerPolicy("key", "tok"),
        ),
    )


async def _call(
    resource: AccountTransactionsResource | AsyncAccountTransactionsResource,
    portfolio_id: str,
    account_number: str,
) -> None:
    if isinstance(resource, AsyncAccountTransactionsResource):
        await resource.get_account_transactions(portfolio_id, account_number)
    else:
        resource.get_account_transactions(portfolio_id, account_number)


_PATH_SAFETY_CASES = (
    pytest.param(
        _make_sync_resource,
        "portfolio_id",
        "../admin",
        id="sync-portfolio_id-traversal",
    ),
    pytest.param(
        _make_sync_resource,
        "portfolio_id",
        "P-1/../../secret",
        id="sync-portfolio_id-slash",
    ),
    pytest.param(
        _make_sync_resource,
        "portfolio_id",
        "P 1",
        id="sync-portfolio_id-space",
    ),
    pytest.param(
        _make_sync_resource,
        "portfolio_id",
        "",
        id="sync-portfolio_id-empty",
    ),
    pytest.param(
        _make_sync_resource,
        "portfolio_id",
        "P\x001",
        id="sync-portfolio_id-null",
    ),
    pytest.param(
        _make_sync_resource,
        "portfolio_id",
        "P-1\n",
        id="sync-portfolio_id-newline",
    ),
    pytest.param(
        _make_sync_resource,
        "portfolio_id",
        "P-1\t",
        id="sync-portfolio_id-tab",
    ),
    pytest.param(
        _make_sync_resource,
        "account_number",
        "../evil",
        id="sync-account_number-traversal",
    ),
    pytest.param(
        _make_sync_resource,
        "account_number",
        "ACC 42",
        id="sync-account_number-space",
    ),
    pytest.param(
        _make_sync_resource,
        "account_number",
        "",
        id="sync-account_number-empty",
    ),
    pytest.param(
        _make_sync_resource,
        "account_number",
        "ACC/42",
        id="sync-account_number-slash",
    ),
    pytest.param(
        _make_sync_resource,
        "account_number",
        "ACC\n42",
        id="sync-account_number-newline",
    ),
    pytest.param(
        _make_async_resource,
        "portfolio_id",
        "P/1",
        id="async-portfolio_id-slash",
    ),
    pytest.param(
        _make_async_resource,
        "portfolio_id",
        "../admin",
        id="async-portfolio_id-traversal",
    ),
    pytest.param(
        _make_async_resource,
        "portfolio_id",
        "P 1",
        id="async-portfolio_id-space",
    ),
    pytest.param(
        _make_async_resource,
        "account_number",
        "exante/abc",
        id="async-account_number-slash",
    ),
    pytest.param(
        _make_async_resource,
        "account_number",
        "../evil",
        id="async-account_number-traversal",
    ),
    pytest.param(
        _make_async_resource,
        "account_number",
        "ACC 42",
        id="async-account_number-space",
    ),
)


@pytest.mark.asyncio
@pytest.mark.parametrize("make_resource, identifier, bad_id", _PATH_SAFETY_CASES)
class TestAccountTransactionsPathSafety:
    """Path segments are validated before URL interpolation."""

    async def test_rejects_bad_identifier(
        self,
        make_resource: Callable[
            [],
            Union[AccountTransactionsResource, AsyncAccountTransactionsResource],
        ],
        identifier: str,
        bad_id: str,
    ) -> None:
        resource = make_resource()
        portfolio_id = bad_id if identifier == "portfolio_id" else "P-1"
        account_number = bad_id if identifier == "account_number" else "ACC-42"
        with pytest.raises(ValueError, match=f"{identifier}.*invalid characters"):
            await _call(resource, portfolio_id, account_number)


class TestAccountTransactionListFiltersValidation:
    """AccountTransactionListFilters rejects invalid pagination at construction."""

    @pytest.mark.parametrize(
        "page_offset,page_size,match",
        [
            (-1, None, "page_offset"),
            (None, 0, "page_size"),
        ],
    )
    def test_invalid_pagination_raises(
        self,
        page_offset: int | None,
        page_size: int | None,
        match: str,
    ) -> None:
        with pytest.raises(ValueError, match=match):
            AccountTransactionListFilters(page_offset=page_offset, page_size=page_size)

    def test_valid_pagination(self) -> None:
        f = AccountTransactionListFilters(page_offset=0, page_size=1)
        assert f.page_offset == 0
        assert f.page_size == 1
        f2 = AccountTransactionListFilters()
        assert f2.page_offset is None
        assert f2.page_size is None
