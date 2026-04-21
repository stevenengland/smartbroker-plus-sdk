"""Tests for the TransactionsResource."""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

from types import MappingProxyType
from typing import Final, cast

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_api import Transaction, TransactionStatus, TransactionStatusValue
from smartbroker_plus_api.exceptions import (
    AuthenticationError,
    AuthorizationError,
    NotFoundError,
)
from smartbroker_plus_api._resources._transactions import (
    AsyncTransactionsResource,
    TransactionsResource,
)
from smartbroker_plus_api._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)
from smartbroker_plus_api._transport._auth_policy import (
    AsyncBearerOnlyPolicy,
    BearerOnlyPolicy,
)
from tests.transport.conftest import async_future

_BASE_URL = "https://api.example.com"
_PENDING_URL = "https://api.example.com/transaction-service/api/v1/transactions/me"
_TXN_ID = "abc12345-0000-0000-0000-000000000000"
_STATUS_URL = f"{_PENDING_URL}/{_TXN_ID}/status"
_AUTH_HEADER: Final = MappingProxyType({"Authorization": "Bearer tok"})


def _transaction_json() -> dict[str, object]:
    return {
        "id": _TXN_ID,
        "profileId": "prof-uuid-001",
        "title": "Test transaction",
        "calculatedTan": "999999",
        "details": [],
        "status": "PENDING",
        "mode": "SIGNATURE",
        "createdAt": "2024-01-01T12:00:00Z",
    }


def _status_json(status: str = "PENDING") -> dict[str, object]:
    return {"status": status}


def _make_list_response() -> httpx.Response:
    return httpx.Response(
        200,
        json=[_transaction_json()],
        request=httpx.Request("GET", _PENDING_URL),
    )


def _make_status_response(status: str = "PENDING") -> httpx.Response:
    return httpx.Response(
        200,
        json=_status_json(status),
        request=httpx.Request("GET", _STATUS_URL),
    )


class _SyncAdapter:
    def __init__(self) -> None:
        raw = mock(httpx.Client)
        self.raw = raw
        http = HttpTransport(client=raw, auth=BearerOnlyPolicy("tok"))
        self.resource = TransactionsResource(http=http, base_url=_BASE_URL)

    async def list_pending(self) -> list[Transaction]:
        return self.resource.list_pending()

    async def get_status(self, transaction_id: str) -> TransactionStatus:
        return self.resource.get_status(transaction_id)


class _AsyncAdapter:
    def __init__(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        self.raw = raw
        http = AsyncHttpTransport(client=raw, auth=AsyncBearerOnlyPolicy("tok"))
        self.resource = AsyncTransactionsResource(http=http, base_url=_BASE_URL)

    async def list_pending(self) -> list[Transaction]:
        return await self.resource.list_pending()

    async def get_status(self, transaction_id: str) -> TransactionStatus:
        return await self.resource.get_status(transaction_id)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "make_adapter",
    [_SyncAdapter, _AsyncAdapter],
    ids=["sync", "async"],
)
class TestListPending:
    async def test_calls_correct_url(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()
        if isinstance(adapter, _SyncAdapter):
            when(adapter.raw).request(...).thenReturn(_make_list_response())
        else:
            when(adapter.raw).request(...).thenReturn(
                async_future(_make_list_response())
            )

        await adapter.list_pending()

        verify(adapter.raw).request(
            "GET",
            _PENDING_URL,
            headers=_AUTH_HEADER,
            json=None,
            params=None,
        )

    async def test_returns_list_of_transactions(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()
        if isinstance(adapter, _SyncAdapter):
            when(adapter.raw).request(...).thenReturn(_make_list_response())
        else:
            when(adapter.raw).request(...).thenReturn(
                async_future(_make_list_response())
            )

        result = await adapter.list_pending()

        assert len(result) == 1
        assert isinstance(result[0], Transaction)
        assert result[0].id == _TXN_ID

    async def test_returns_empty_list_when_no_pending(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        empty_response = httpx.Response(
            200,
            json=[],
            request=httpx.Request("GET", _PENDING_URL),
        )
        adapter = make_adapter()
        if isinstance(adapter, _SyncAdapter):
            when(adapter.raw).request(...).thenReturn(empty_response)
        else:
            when(adapter.raw).request(...).thenReturn(async_future(empty_response))

        result = await adapter.list_pending()
        assert result == []

    @pytest.mark.parametrize(
        ("status_code", "exc_class"),
        [
            (401, AuthenticationError),
            (403, AuthorizationError),
        ],
        ids=["401-authn", "403-authz"],
    )
    async def test_raises_on_auth_error(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
        status_code: int,
        exc_class: type[AuthenticationError] | type[AuthorizationError],
    ) -> None:
        error_response = httpx.Response(
            status_code,
            json={"status": status_code, "title": "Unauthorized"},
            request=httpx.Request("GET", _PENDING_URL),
        )
        adapter = make_adapter()
        if isinstance(adapter, _SyncAdapter):
            when(adapter.raw).request(...).thenReturn(error_response)
        else:
            when(adapter.raw).request(...).thenReturn(async_future(error_response))

        with pytest.raises(exc_class):
            await adapter.list_pending()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "make_adapter",
    [_SyncAdapter, _AsyncAdapter],
    ids=["sync", "async"],
)
class TestGetStatus:
    async def test_calls_correct_url(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()
        if isinstance(adapter, _SyncAdapter):
            when(adapter.raw).request(...).thenReturn(_make_status_response())
        else:
            when(adapter.raw).request(...).thenReturn(
                async_future(_make_status_response())
            )

        await adapter.get_status(_TXN_ID)

        verify(adapter.raw).request(
            "GET",
            _STATUS_URL,
            headers=_AUTH_HEADER,
            json=None,
            params=None,
        )

    async def test_returns_transaction_status(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()
        if isinstance(adapter, _SyncAdapter):
            when(adapter.raw).request(...).thenReturn(_make_status_response("APPROVED"))
        else:
            when(adapter.raw).request(...).thenReturn(
                async_future(_make_status_response("APPROVED"))
            )

        result = await adapter.get_status(_TXN_ID)

        assert isinstance(result, TransactionStatus)
        assert result.status == TransactionStatusValue.APPROVED

    async def test_raises_not_found_on_404(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        not_found = httpx.Response(
            404,
            json={"status": 404, "title": "Not Found"},
            request=httpx.Request("GET", _STATUS_URL),
        )
        adapter = make_adapter()
        if isinstance(adapter, _SyncAdapter):
            when(adapter.raw).request(...).thenReturn(not_found)
        else:
            when(adapter.raw).request(...).thenReturn(async_future(not_found))

        with pytest.raises(NotFoundError):
            await adapter.get_status(_TXN_ID)

    async def test_raises_validation_error_on_unsafe_transaction_id(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()

        with pytest.raises(ValueError):
            await adapter.get_status("../../../etc/passwd")

    @pytest.mark.parametrize(
        ("status_code", "exc_class"),
        [
            (401, AuthenticationError),
            (403, AuthorizationError),
        ],
        ids=["401-authn", "403-authz"],
    )
    async def test_raises_on_auth_error(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
        status_code: int,
        exc_class: type[AuthenticationError] | type[AuthorizationError],
    ) -> None:
        error_response = httpx.Response(
            status_code,
            json={"status": status_code, "title": "Unauthorized"},
            request=httpx.Request("GET", _STATUS_URL),
        )
        adapter = make_adapter()
        if isinstance(adapter, _SyncAdapter):
            when(adapter.raw).request(...).thenReturn(error_response)
        else:
            when(adapter.raw).request(...).thenReturn(async_future(error_response))

        with pytest.raises(exc_class):
            await adapter.get_status(_TXN_ID)
