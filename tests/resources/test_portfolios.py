"""Tests for the Portfolios resource."""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

from typing import cast

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_api import Portfolio, PortfolioType
from smartbroker_plus_api._resources._portfolios import (
    AsyncPortfolios,
    Portfolios,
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


def _portfolio_json() -> dict[str, object]:
    return {
        "id": "P-100",
        "firstName": "Max",
        "lastName": "Mustermann",
        "portfolioName": "Hauptdepot",
        "currency": "EUR",
        "value": 50000.0,
        "portfolioType": "TRADING",
        "tradingAllowed": True,
        "accounts": [],
        "cryptoAccounts": [],
        "securityAccounts": [],
    }


class TestPortfoliosSync:
    """Sync Portfolios resource calls the transport layer correctly."""

    def test_get_portfolios_returns_typed_list(self) -> None:
        raw_client = mock(httpx.Client)
        response = httpx.Response(
            200,
            json=[_portfolio_json()],
            request=httpx.Request("GET", "http://test/v1/portfolios"),
        )
        when(raw_client).request(...).thenReturn(response)

        http = HttpTransport(client=raw_client, auth=ApiKeyBearerPolicy("key", "tok"))
        portfolios = Portfolios(http)
        result = portfolios.get_portfolios()

        assert len(result) == 1
        assert isinstance(result[0], Portfolio)
        assert result[0].id == "P-100"
        assert result[0].portfolio_type == PortfolioType.TRADING

    def test_get_portfolios_calls_correct_path(self) -> None:
        raw_client = mock(httpx.Client)
        response = httpx.Response(
            200,
            json=[],
            request=httpx.Request("GET", "http://test/v1/portfolios"),
        )
        when(raw_client).request(
            "GET",
            "/v1/portfolios",
            headers={"Authorization": "Bearer tok", "X-API-KEY": "key"},
            json=None,
            params=None,
        ).thenReturn(response)

        http = HttpTransport(client=raw_client, auth=ApiKeyBearerPolicy("key", "tok"))
        portfolios = Portfolios(http)
        portfolios.get_portfolios()

        verify(raw_client).request(
            "GET",
            "/v1/portfolios",
            headers={"Authorization": "Bearer tok", "X-API-KEY": "key"},
            json=None,
            params=None,
        )

    def test_get_portfolios_returns_empty_list(self) -> None:
        raw_client = mock(httpx.Client)
        response = httpx.Response(
            200,
            json=[],
            request=httpx.Request("GET", "http://test/v1/portfolios"),
        )
        when(raw_client).request(...).thenReturn(response)

        http = HttpTransport(client=raw_client, auth=ApiKeyBearerPolicy("key", "tok"))
        portfolios = Portfolios(http)

        assert portfolios.get_portfolios() == []

    def test_get_portfolios_multiple_portfolios(self) -> None:
        second = _portfolio_json()
        second["id"] = "P-200"
        second["portfolioType"] = "INTEREST"
        second["portfolioName"] = "Zinskonto"

        raw_client = mock(httpx.Client)
        response = httpx.Response(
            200,
            json=[_portfolio_json(), second],
            request=httpx.Request("GET", "http://test/v1/portfolios"),
        )
        when(raw_client).request(...).thenReturn(response)

        http = HttpTransport(client=raw_client, auth=ApiKeyBearerPolicy("key", "tok"))
        portfolios = Portfolios(http)
        result = portfolios.get_portfolios()

        assert len(result) == 2
        assert result[1].portfolio_type == PortfolioType.INTEREST


@pytest.mark.asyncio
class TestPortfoliosAsync:
    """Async Portfolios resource mirrors sync behavior."""

    async def test_get_portfolios_returns_typed_list(self) -> None:
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        response = httpx.Response(
            200,
            json=[_portfolio_json()],
            request=httpx.Request("GET", "http://test/v1/portfolios"),
        )
        when(raw_client).request(...).thenReturn(async_future(response))

        http = AsyncHttpTransport(
            client=raw_client,
            auth=AsyncApiKeyBearerPolicy(
                "key",
                "tok",
            ),
        )
        portfolios = AsyncPortfolios(http)
        result = await portfolios.get_portfolios()

        assert len(result) == 1
        assert isinstance(result[0], Portfolio)
        assert result[0].id == "P-100"

    async def test_get_portfolios_returns_empty_list(self) -> None:
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        response = httpx.Response(
            200,
            json=[],
            request=httpx.Request("GET", "http://test/v1/portfolios"),
        )
        when(raw_client).request(...).thenReturn(async_future(response))

        http = AsyncHttpTransport(
            client=raw_client,
            auth=AsyncApiKeyBearerPolicy(
                "key",
                "tok",
            ),
        )
        portfolios = AsyncPortfolios(http)

        assert await portfolios.get_portfolios() == []
