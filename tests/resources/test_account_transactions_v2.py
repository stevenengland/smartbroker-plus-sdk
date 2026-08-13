"""Tests for the V2 AccountTransactions resource method.

Runs the same cases against both twins, so a hand-edited sync copy that had
drifted from its async source would fail here rather than in production.
"""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

import inspect
from datetime import date
from typing import cast

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_sdk import (
    AccountTransactionsV2,
    AccountTransactionV2ListFilters,
    Paging,
    SortDirection,
    TransactionDateMode,
    TransactionSortField,
    TransactionState,
)
from smartbroker_plus_sdk._resources._account_transactions import (
    AccountTransactions as AccountTransactionsResource,
)
from smartbroker_plus_sdk._resources._account_transactions_async import (
    AsyncAccountTransactions as AsyncAccountTransactionsResource,
)
from smartbroker_plus_sdk._transport._auth_policy import (
    ApiKeyBearerPolicy,
    AsyncApiKeyBearerPolicy,
)
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)

_PORTFOLIO = "P-1"
_ACCOUNT = "ACC-42"
_PATH = f"/b2b/api/v2/portfolios/{_PORTFOLIO}/account/{_ACCOUNT}/transactions"
_V1_PATH = f"/b2b/api/v1/portfolios/{_PORTFOLIO}/accounttransactions/{_ACCOUNT}"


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


def _make_response(json_body: object) -> httpx.Response:
    return httpx.Response(
        200,
        json=json_body,
        request=httpx.Request("GET", "http://test/"),
    )


def _default_headers() -> dict[str, str]:
    return {"Authorization": "Bearer tok", "X-API-KEY": "key"}


class _SyncAdapter:
    def __init__(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(...).thenReturn(
            _make_response(_account_transactions_json()),
        )
        self.resource = AccountTransactionsResource(
            HttpTransport(client=raw, auth=ApiKeyBearerPolicy("key", "tok")),
        )
        self.raw_client = raw

    async def get_account_transactions_v2(
        self,
        portfolio_id: str,
        account_number: str,
        filters: AccountTransactionV2ListFilters | None = None,
    ) -> AccountTransactionsV2:
        return self.resource.get_account_transactions_v2(
            portfolio_id, account_number=account_number, filters=filters
        )


class _AsyncAdapter:
    def __init__(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(
            _make_response(_account_transactions_json()),
        )
        self.resource = AsyncAccountTransactionsResource(
            AsyncHttpTransport(client=raw, auth=AsyncApiKeyBearerPolicy("key", "tok")),
        )
        self.raw_client = raw

    async def get_account_transactions_v2(
        self,
        portfolio_id: str,
        account_number: str,
        filters: AccountTransactionV2ListFilters | None = None,
    ) -> AccountTransactionsV2:
        return await self.resource.get_account_transactions_v2(
            portfolio_id, account_number=account_number, filters=filters
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "make_adapter",
    [_SyncAdapter, _AsyncAdapter],
    ids=["sync", "async"],
)
class TestAccountTransactionsV2:
    """Both twins dispatch and parse the V2 listing identically."""

    async def test_dispatches_to_the_v2_path(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()

        await adapter.get_account_transactions_v2(_PORTFOLIO, _ACCOUNT)

        verify(adapter.raw_client).request(
            "GET",
            _PATH,
            headers=_default_headers(),
            json=None,
            params=None,
        )

    async def test_does_not_reach_for_the_v1_path(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()

        await adapter.get_account_transactions_v2(_PORTFOLIO, _ACCOUNT)

        verify(adapter.raw_client, times=0).request(
            "GET",
            _V1_PATH,
            headers=_default_headers(),
            json=None,
            params=None,
        )

    async def test_returns_the_typed_v2_model(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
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

    async def test_serialises_paging_and_the_bruno_sort_vocabulary(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()
        filters = AccountTransactionV2ListFilters(
            paging=Paging(page_offset=1, page_size=5),
            sort_direction=SortDirection.ASC,
            sort_fields=[TransactionSortField.BOOKING_DATE],
        )

        await adapter.get_account_transactions_v2(_PORTFOLIO, _ACCOUNT, filters=filters)

        verify(adapter.raw_client).request(
            "GET",
            _PATH,
            headers=_default_headers(),
            json=None,
            params={
                "pageOffset": "1",
                "pageSize": "5",
                "sortDirection": "ASC",
                "sortFields": ["BOOKING_DATE"],
            },
        )

    async def test_serialises_the_confirmed_filter_surface(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        """Both twins reach the wire with the same date window and flag."""
        adapter = make_adapter()
        filters = AccountTransactionV2ListFilters(
            date_from=date(2026, 8, 1),
            date_to=date(2026, 8, 13),
            date_mode=TransactionDateMode.VALUE_DATE,
            show_executed_transactions=False,
        )

        await adapter.get_account_transactions_v2(_PORTFOLIO, _ACCOUNT, filters=filters)

        verify(adapter.raw_client).request(
            "GET",
            _PATH,
            headers=_default_headers(),
            json=None,
            params={
                "pageOffset": "1",
                "pageSize": "20",
                "dateFrom": "2026-08-01",
                "dateTo": "2026-08-13",
                "dateMode": "VALUE_DATE",
                "showExecutedTransactions": "false",
            },
        )


def test_get_account_transactions_v2_is_coroutine() -> None:
    raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
    resource = AsyncAccountTransactionsResource(
        AsyncHttpTransport(client=raw, auth=AsyncApiKeyBearerPolicy("key", "tok"))
    )

    assert inspect.iscoroutinefunction(resource.get_account_transactions_v2)


def test_the_sync_twin_is_not_a_coroutine() -> None:
    raw = mock(httpx.Client)
    resource = AccountTransactionsResource(
        HttpTransport(client=raw, auth=ApiKeyBearerPolicy("key", "tok"))
    )

    assert not inspect.iscoroutinefunction(resource.get_account_transactions_v2)
