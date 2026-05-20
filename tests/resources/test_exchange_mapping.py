"""Tests for ExchangeMappingResource and AsyncExchangeMappingResource.

Exercises internal resource layer; retains internal imports per public-surface
exception rule (see issue #45).
"""

import inspect
from typing import cast

import httpx
import pytest
from mockito import mock, when

from smartbroker_plus_sdk import ExchangeMapping, ExchangeMappingList
from smartbroker_plus_sdk.exceptions import SmartbrokerApiError
from smartbroker_plus_sdk._resources._exchange_mapping import (
    AsyncExchangeMappingResource,
    ExchangeMappingResource,
)
from smartbroker_plus_sdk._transport._auth_policy import (
    AsyncBearerOnlyPolicy,
    BearerOnlyPolicy,
)
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)


def _entry_json() -> dict[str, object]:
    return {"coperitusNaming": "NAD", "arivaNaming": "NASDAQ", "name": "NASDAQ (US)"}


def _list_json() -> dict[str, object]:
    return {"exchangeMappingEntries": [_entry_json()]}


def _make_response(json_body: object) -> httpx.Response:
    return httpx.Response(
        200, json=json_body, request=httpx.Request("GET", "http://test/")
    )


def _make_error_response(status_code: int) -> httpx.Response:
    return httpx.Response(
        status_code,
        json={"status": status_code, "title": "Error", "detail": "some error"},
        request=httpx.Request("GET", "http://test/"),
    )


class _SyncAdapter:
    def __init__(self, response: httpx.Response | None = None) -> None:
        self.raw = mock(httpx.Client)
        when(self.raw).request(...).thenReturn(
            _make_response(_list_json()) if response is None else response
        )
        self.resource = ExchangeMappingResource(
            http=HttpTransport(client=self.raw, auth=BearerOnlyPolicy("tok"))
        )

    async def list(self) -> ExchangeMappingList:
        return self.resource.list()


class _AsyncAdapter:
    def __init__(self, response: httpx.Response | None = None) -> None:
        self.raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(self.raw).request(...).thenReturn(
            _make_response(_list_json()) if response is None else response
        )
        self.resource = AsyncExchangeMappingResource(
            http=AsyncHttpTransport(client=self.raw, auth=AsyncBearerOnlyPolicy("tok"))
        )

    async def list(self) -> ExchangeMappingList:
        return await self.resource.list()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "make_adapter",
    [_SyncAdapter, _AsyncAdapter],
    ids=["sync", "async"],
)
class TestExchangeMappingResource:
    async def test_list_returns_exchange_mapping_list(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()

        result = await adapter.list()

        assert isinstance(result, ExchangeMappingList)

    async def test_list_entries_are_exchange_mapping_instances(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()

        result = await adapter.list()

        assert len(result.entries) == 1
        assert isinstance(result.entries[0], ExchangeMapping)

    async def test_list_entry_fields_parsed(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()

        result = await adapter.list()

        entry = result.entries[0]
        assert entry.coperitus_naming == "NAD"
        assert entry.ariva_naming == "NASDAQ"
        assert entry.name == "NASDAQ (US)"

    async def test_vendor_error_raises_smartbroker_api_error(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter(response=_make_error_response(422))

        with pytest.raises(SmartbrokerApiError):
            await adapter.list()

    async def test_vendor_error_does_not_leak_httpx(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter(response=_make_error_response(422))

        with pytest.raises(SmartbrokerApiError) as exc_info:
            await adapter.list()
        assert not isinstance(exc_info.value, httpx.HTTPStatusError)


def test_async_list_is_coroutine() -> None:
    raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
    resource = AsyncExchangeMappingResource(
        http=AsyncHttpTransport(client=raw, auth=AsyncBearerOnlyPolicy("tok"))
    )
    assert inspect.iscoroutinefunction(resource.list)
