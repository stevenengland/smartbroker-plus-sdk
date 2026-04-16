"""Tests for the Marketstate resource."""

from typing import cast

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_api.models.marketstate import Marketstate, QuoteData
from smartbroker_plus_api.resources.marketstate import (
    AsyncMarketstateResource,
    MarketstateResource,
)
from smartbroker_plus_api.transport.http_client import AsyncHttpClient, HttpClient
from tests.transport.conftest import async_future


def _marketstate_json() -> dict[str, object]:
    return {
        "isin": "DE000A0KRJS4",
        "sourceId": "src-1",
        "currency": "EUR",
        "quotationType": "REALTIME",
        "quality": "GOOD",
        "bid": {"value": 45678.9, "quantity": 0.5, "datetime": "2024-04-15T12:00:01Z"},
        "ask": {"value": 45679.0, "quantity": 0.5, "datetime": "2024-04-15T12:00:01Z"},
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
        when(raw).request(...).thenReturn(_make_response(_marketstate_json()))
        self.resource = MarketstateResource(
            HttpClient(client=raw, api_key="key", bearer_token="tok"),
        )
        self.raw_client = raw

    async def get_crypto_prices(self, isin: str) -> Marketstate:
        return self.resource.get_crypto_prices(isin)


class _AsyncAdapter:
    def __init__(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(
            async_future(_make_response(_marketstate_json())),
        )
        self.resource = AsyncMarketstateResource(
            AsyncHttpClient(client=raw, api_key="key", bearer_token="tok"),
        )
        self.raw_client = raw

    async def get_crypto_prices(self, isin: str) -> Marketstate:
        return await self.resource.get_crypto_prices(isin)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "make_adapter",
    [_SyncAdapter, _AsyncAdapter],
    ids=["sync", "async"],
)
class TestMarketstateResource:
    """Sync and async Marketstate resource calls transport correctly."""

    async def test_get_crypto_prices_calls_correct_path(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()
        await adapter.get_crypto_prices("DE000A0KRJS4")

        verify(adapter.raw_client).request(
            "GET",
            "/v1/marketstate",
            headers=_default_headers(),
            json=None,
            params={"isin": "DE000A0KRJS4"},
        )

    async def test_get_crypto_prices_returns_typed_model(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()
        result = await adapter.get_crypto_prices("DE000A0KRJS4")

        assert isinstance(result, Marketstate)
        assert result.isin == "DE000A0KRJS4"
        assert result.currency == "EUR"
        assert isinstance(result.bid, QuoteData)
        assert isinstance(result.ask, QuoteData)


def _make_sync_resource() -> MarketstateResource:
    return MarketstateResource(
        HttpClient(client=mock(httpx.Client), api_key="key", bearer_token="tok"),
    )


def _make_async_resource() -> AsyncMarketstateResource:
    return AsyncMarketstateResource(
        AsyncHttpClient(
            client=cast(httpx.AsyncClient, mock(httpx.AsyncClient)),
            api_key="key",
            bearer_token="tok",
        ),
    )


_INVALID_ISIN_CASES = (
    pytest.param("", id="empty"),
    pytest.param("   ", id="whitespace-only"),
    pytest.param("DE 000A0KRJS4", id="space-in"),
    pytest.param("DE/000A0KRJS4", id="slash"),
    pytest.param("DE\n000A0KRJS4", id="newline"),
    pytest.param("../evil", id="traversal"),
)


@pytest.mark.parametrize("bad_isin", _INVALID_ISIN_CASES)
class TestMarketstateResourceValidationSync:
    """Sync MarketstateResource validates isin before making a request."""

    def test_invalid_isin_raises_value_error(self, bad_isin: str) -> None:
        resource = _make_sync_resource()
        with pytest.raises(ValueError, match="isin"):
            resource.get_crypto_prices(bad_isin)


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_isin", _INVALID_ISIN_CASES)
class TestMarketstateResourceValidationAsync:
    """Async MarketstateResource validates isin before making a request."""

    async def test_invalid_isin_raises_value_error(self, bad_isin: str) -> None:
        resource = _make_async_resource()
        with pytest.raises(ValueError, match="isin"):
            await resource.get_crypto_prices(bad_isin)
