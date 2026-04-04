"""Tests for the Tradeability resource."""

from typing import cast

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_api.models.tradeability import Tradeability
from smartbroker_plus_api.resources.tradeability import (
    AsyncTradeability,
    Tradeability as TradeabilityResource,
)
from smartbroker_plus_api.transport.http_client import AsyncHttpClient, HttpClient
from tests.transport.conftest import async_future


def _tradeability_json() -> dict[str, object]:
    return {
        "tradeable": True,
        "buy": {
            "authorized": True,
            "tradeable": True,
            "assetDetails": {
                "name": "Nvidia Corp.",
                "isin": "US67066G1040",
                "quotation": "UNIT",
                "instrumentType": "SHARE",
                "isPriipNecessary": False,
                "isKidAvailable": True,
            },
            "riskHints": [],
            "exchanges": [
                {
                    "shortCode": "NAD",
                    "displayName": "NASDAQ",
                    "currencyShortCode": "USD",
                    "models": ["MARKET", "LIMIT"],
                    "validityTypes": ["GOOD_FOR_THE_DAY"],
                }
            ],
            "authorizedReasons": [],
            "tradeableReasons": [],
        },
        "sell": None,
    }


def _make_sync_http(response: httpx.Response) -> HttpClient:
    raw = mock(httpx.Client)
    when(raw).request(...).thenReturn(response)
    return HttpClient(client=raw, api_key="key", bearer_token="tok")


def _make_response(json_body: object) -> httpx.Response:
    return httpx.Response(
        200,
        json=json_body,
        request=httpx.Request("GET", "http://test/"),
    )


class TestTradeabilitySync:
    """Sync Tradeability resource calls transport with correct paths and params."""

    def test_check_tradeability_calls_v2_path(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "GET",
            "/v2/portfolios/P-1/tradeability/US67066G1040",
            headers={"Authorization": "Bearer tok", "X-API-KEY": "key"},
            json=None,
            params=None,
        ).thenReturn(_make_response(_tradeability_json()))

        resource = TradeabilityResource(
            HttpClient(client=raw, api_key="key", bearer_token="tok")
        )
        resource.check_tradeability("P-1", "US67066G1040")

        verify(raw).request(
            "GET",
            "/v2/portfolios/P-1/tradeability/US67066G1040",
            headers={"Authorization": "Bearer tok", "X-API-KEY": "key"},
            json=None,
            params=None,
        )

    def test_check_tradeability_passes_check_portfolio_true(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "GET",
            "/v2/portfolios/P-1/tradeability/US67066G1040",
            headers={"Authorization": "Bearer tok", "X-API-KEY": "key"},
            json=None,
            params={"checkPortfolio": "true"},
        ).thenReturn(_make_response(_tradeability_json()))

        resource = TradeabilityResource(
            HttpClient(client=raw, api_key="key", bearer_token="tok")
        )
        resource.check_tradeability("P-1", "US67066G1040", check_portfolio=True)

        verify(raw).request(
            "GET",
            "/v2/portfolios/P-1/tradeability/US67066G1040",
            headers={"Authorization": "Bearer tok", "X-API-KEY": "key"},
            json=None,
            params={"checkPortfolio": "true"},
        )

    def test_check_tradeability_passes_check_portfolio_false(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(...).thenReturn(_make_response(_tradeability_json()))

        resource = TradeabilityResource(
            HttpClient(client=raw, api_key="key", bearer_token="tok")
        )
        resource.check_tradeability("P-1", "US67066G1040", check_portfolio=False)

        verify(raw).request(
            "GET",
            "/v2/portfolios/P-1/tradeability/US67066G1040",
            headers={"Authorization": "Bearer tok", "X-API-KEY": "key"},
            json=None,
            params={"checkPortfolio": "false"},
        )

    def test_check_tradeability_returns_typed_model(self) -> None:
        http = _make_sync_http(_make_response(_tradeability_json()))
        result = TradeabilityResource(http).check_tradeability("P-1", "US67066G1040")

        assert isinstance(result, Tradeability)
        assert result.tradeable is True
        assert result.buy is not None
        assert result.buy.asset_details is not None
        assert result.buy.asset_details.name == "Nvidia Corp."

    def test_check_tradeability_with_account_calls_correct_path(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "GET",
            "/v2/portfolios/P-1/account/ACC-99/tradeability/US67066G1040",
            headers={"Authorization": "Bearer tok", "X-API-KEY": "key"},
            json=None,
            params=None,
        ).thenReturn(_make_response(_tradeability_json()))

        resource = TradeabilityResource(
            HttpClient(client=raw, api_key="key", bearer_token="tok")
        )
        resource.check_tradeability_with_account("P-1", "US67066G1040", "ACC-99")

        verify(raw).request(
            "GET",
            "/v2/portfolios/P-1/account/ACC-99/tradeability/US67066G1040",
            headers={"Authorization": "Bearer tok", "X-API-KEY": "key"},
            json=None,
            params=None,
        )

    def test_check_tradeability_with_account_passes_check_portfolio(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(...).thenReturn(_make_response(_tradeability_json()))

        resource = TradeabilityResource(
            HttpClient(client=raw, api_key="key", bearer_token="tok")
        )
        resource.check_tradeability_with_account(
            "P-1", "US67066G1040", "ACC-99", check_portfolio=True
        )

        verify(raw).request(
            "GET",
            "/v2/portfolios/P-1/account/ACC-99/tradeability/US67066G1040",
            headers={"Authorization": "Bearer tok", "X-API-KEY": "key"},
            json=None,
            params={"checkPortfolio": "true"},
        )

    def test_check_tradeability_v1_calls_correct_path_and_params(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "GET",
            "/v1/portfolios/P-1/orders/tradeability",
            headers={"Authorization": "Bearer tok", "X-API-KEY": "key"},
            json=None,
            params={"isin": "US67066G1040"},
        ).thenReturn(_make_response(_tradeability_json()))

        resource = TradeabilityResource(
            HttpClient(client=raw, api_key="key", bearer_token="tok")
        )
        resource.check_tradeability_v1("P-1", "US67066G1040")

        verify(raw).request(
            "GET",
            "/v1/portfolios/P-1/orders/tradeability",
            headers={"Authorization": "Bearer tok", "X-API-KEY": "key"},
            json=None,
            params={"isin": "US67066G1040"},
        )

    def test_check_tradeability_v1_returns_typed_model(self) -> None:
        http = _make_sync_http(_make_response(_tradeability_json()))
        result = TradeabilityResource(http).check_tradeability_v1("P-1", "US67066G1040")

        assert isinstance(result, Tradeability)
        assert result.tradeable is True


@pytest.mark.asyncio
class TestTradeabilityAsync:
    """Async Tradeability resource mirrors sync behavior."""

    async def test_check_tradeability_calls_v2_path(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(
            "GET",
            "/v2/portfolios/P-1/tradeability/US67066G1040",
            headers={"Authorization": "Bearer tok", "X-API-KEY": "key"},
            json=None,
            params=None,
        ).thenReturn(async_future(_make_response(_tradeability_json())))

        resource = AsyncTradeability(
            AsyncHttpClient(client=raw, api_key="key", bearer_token="tok")
        )
        await resource.check_tradeability("P-1", "US67066G1040")

        verify(raw).request(
            "GET",
            "/v2/portfolios/P-1/tradeability/US67066G1040",
            headers={"Authorization": "Bearer tok", "X-API-KEY": "key"},
            json=None,
            params=None,
        )

    async def test_check_tradeability_returns_typed_model(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(
            async_future(_make_response(_tradeability_json()))
        )
        http = AsyncHttpClient(client=raw, api_key="key", bearer_token="tok")
        result = await AsyncTradeability(http).check_tradeability("P-1", "US67066G1040")

        assert isinstance(result, Tradeability)
        assert result.tradeable is True

    async def test_check_tradeability_passes_check_portfolio_true(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(
            "GET",
            "/v2/portfolios/P-1/tradeability/US67066G1040",
            headers={"Authorization": "Bearer tok", "X-API-KEY": "key"},
            json=None,
            params={"checkPortfolio": "true"},
        ).thenReturn(async_future(_make_response(_tradeability_json())))

        resource = AsyncTradeability(
            AsyncHttpClient(client=raw, api_key="key", bearer_token="tok")
        )
        await resource.check_tradeability("P-1", "US67066G1040", check_portfolio=True)

        verify(raw).request(
            "GET",
            "/v2/portfolios/P-1/tradeability/US67066G1040",
            headers={"Authorization": "Bearer tok", "X-API-KEY": "key"},
            json=None,
            params={"checkPortfolio": "true"},
        )

    async def test_check_tradeability_passes_check_portfolio_false(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(
            async_future(_make_response(_tradeability_json()))
        )

        resource = AsyncTradeability(
            AsyncHttpClient(client=raw, api_key="key", bearer_token="tok")
        )
        await resource.check_tradeability("P-1", "US67066G1040", check_portfolio=False)

        verify(raw).request(
            "GET",
            "/v2/portfolios/P-1/tradeability/US67066G1040",
            headers={"Authorization": "Bearer tok", "X-API-KEY": "key"},
            json=None,
            params={"checkPortfolio": "false"},
        )

    async def test_check_tradeability_with_account_calls_correct_path(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(
            "GET",
            "/v2/portfolios/P-1/account/ACC-99/tradeability/US67066G1040",
            headers={"Authorization": "Bearer tok", "X-API-KEY": "key"},
            json=None,
            params=None,
        ).thenReturn(async_future(_make_response(_tradeability_json())))

        resource = AsyncTradeability(
            AsyncHttpClient(client=raw, api_key="key", bearer_token="tok")
        )
        await resource.check_tradeability_with_account("P-1", "US67066G1040", "ACC-99")

        verify(raw).request(
            "GET",
            "/v2/portfolios/P-1/account/ACC-99/tradeability/US67066G1040",
            headers={"Authorization": "Bearer tok", "X-API-KEY": "key"},
            json=None,
            params=None,
        )

    async def test_check_tradeability_with_account_passes_check_portfolio(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(
            async_future(_make_response(_tradeability_json()))
        )

        resource = AsyncTradeability(
            AsyncHttpClient(client=raw, api_key="key", bearer_token="tok")
        )
        await resource.check_tradeability_with_account(
            "P-1", "US67066G1040", "ACC-99", check_portfolio=True
        )

        verify(raw).request(
            "GET",
            "/v2/portfolios/P-1/account/ACC-99/tradeability/US67066G1040",
            headers={"Authorization": "Bearer tok", "X-API-KEY": "key"},
            json=None,
            params={"checkPortfolio": "true"},
        )

    async def test_check_tradeability_v1_calls_correct_path_and_params(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(
            "GET",
            "/v1/portfolios/P-1/orders/tradeability",
            headers={"Authorization": "Bearer tok", "X-API-KEY": "key"},
            json=None,
            params={"isin": "US67066G1040"},
        ).thenReturn(async_future(_make_response(_tradeability_json())))

        resource = AsyncTradeability(
            AsyncHttpClient(client=raw, api_key="key", bearer_token="tok")
        )
        await resource.check_tradeability_v1("P-1", "US67066G1040")

        verify(raw).request(
            "GET",
            "/v1/portfolios/P-1/orders/tradeability",
            headers={"Authorization": "Bearer tok", "X-API-KEY": "key"},
            json=None,
            params={"isin": "US67066G1040"},
        )

    async def test_check_tradeability_v1_returns_typed_model(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(
            async_future(_make_response(_tradeability_json()))
        )
        http = AsyncHttpClient(client=raw, api_key="key", bearer_token="tok")
        result = await AsyncTradeability(http).check_tradeability_v1(
            "P-1", "US67066G1040"
        )

        assert isinstance(result, Tradeability)
        assert result.tradeable is True
