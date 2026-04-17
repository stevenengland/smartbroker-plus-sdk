"""Tests for SmartbrokerClient and AsyncSmartbrokerClient entry points."""

from typing import cast

import httpx
import pytest
from mockito import mock, when

from smartbroker_plus_api.client import AsyncSmartbrokerClient, SmartbrokerClient
from smartbroker_plus_api.models.portfolios import Portfolio
from smartbroker_plus_api.resources.portfolios import AsyncPortfolios, Portfolios
from smartbroker_plus_api.resources.order_modifications import (
    AsyncOrderModifications,
    OrderModifications,
)
from smartbroker_plus_api.resources.orders import (
    AsyncOrders,
    Orders,
)
from smartbroker_plus_api.resources.orders_v2 import AsyncOrdersV2, OrdersV2
from smartbroker_plus_api.resources.positions import (
    AsyncPositions,
    Positions,
)
from smartbroker_plus_api.resources.account_transactions import (
    AccountTransactionsResource,
    AsyncAccountTransactionsResource,
)
from smartbroker_plus_api.resources.cost_report import AsyncCostReports, CostReports
from smartbroker_plus_api.resources.tradeability import (
    AsyncTradeability,
    Tradeability,
)
from smartbroker_plus_api.resources.health import AsyncHealth, Health
from smartbroker_plus_api.resources.marketstate import (
    AsyncMarketstateResource,
    MarketstateResource,
)
from smartbroker_plus_api.resources.profile import AsyncProfile, Profile
from smartbroker_plus_api.resources.transactions import (
    AsyncTransactionsResource,
    TransactionsResource,
)
from tests.transport.conftest import async_future

BASE_URL = "https://api.example.com"
TOKEN_URL = "https://auth.example.com/realms/test/protocol/openid-connect/token"
API_KEY = "test-api-key"
CLIENT_ID = "test-client-id"
CLIENT_SECRET = "test-secret"


def _token_json() -> dict[str, object]:
    return {
        "access_token": "access_abc",
        "refresh_token": "refresh_xyz",
        "expires_in": 300,
        "token_type": "Bearer",
    }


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


class TestSmartbrokerClientConstruction:
    """SmartbrokerClient can be instantiated with required parameters."""

    def test_requires_base_url(self) -> None:
        with pytest.raises(TypeError):
            SmartbrokerClient(
                base_url="",
                token_url=TOKEN_URL,
                api_key=API_KEY,
                client_id=CLIENT_ID,
            )

    def test_constructs_with_required_params(self) -> None:
        client = SmartbrokerClient(
            base_url=BASE_URL,
            token_url=TOKEN_URL,
            api_key=API_KEY,
            client_id=CLIENT_ID,
            client_secret=CLIENT_SECRET,
        )
        assert client is not None

    def test_client_secret_is_optional(self) -> None:
        client = SmartbrokerClient(
            base_url=BASE_URL,
            token_url=TOKEN_URL,
            api_key=API_KEY,
            client_id=CLIENT_ID,
        )
        assert client is not None

    @pytest.mark.parametrize(
        ("prop", "expected_type"),
        [
            ("portfolios", Portfolios),
            ("tradeability", Tradeability),
            ("orders", Orders),
            ("orders_v2", OrdersV2),
            ("positions", Positions),
            ("order_modifications", OrderModifications),
            ("cost_report", CostReports),
            ("account_transactions", AccountTransactionsResource),
            ("marketstate", MarketstateResource),
            ("profile", Profile),
            ("health", Health),
            ("transactions", TransactionsResource),
        ],
        ids=[
            "portfolios",
            "tradeability",
            "orders",
            "orders_v2",
            "positions",
            "order_modifications",
            "cost_report",
            "account_transactions",
            "marketstate",
            "profile",
            "health",
            "transactions",
        ],
    )
    def test_exposes_resource(self, prop: str, expected_type: type) -> None:
        client = SmartbrokerClient(
            base_url=BASE_URL,
            token_url=TOKEN_URL,
            api_key=API_KEY,
            client_id=CLIENT_ID,
        )
        assert isinstance(getattr(client, prop), expected_type)


class TestAsyncSmartbrokerClientConstruction:
    """AsyncSmartbrokerClient mirrors sync client construction."""

    def test_requires_base_url(self) -> None:
        with pytest.raises(TypeError):
            AsyncSmartbrokerClient(
                base_url="",
                token_url=TOKEN_URL,
                api_key=API_KEY,
                client_id=CLIENT_ID,
            )

    def test_constructs_with_required_params(self) -> None:
        client = AsyncSmartbrokerClient(
            base_url=BASE_URL,
            token_url=TOKEN_URL,
            api_key=API_KEY,
            client_id=CLIENT_ID,
            client_secret=CLIENT_SECRET,
        )
        assert client is not None

    @pytest.mark.parametrize(
        ("prop", "expected_type"),
        [
            ("portfolios", AsyncPortfolios),
            ("tradeability", AsyncTradeability),
            ("orders", AsyncOrders),
            ("orders_v2", AsyncOrdersV2),
            ("positions", AsyncPositions),
            ("order_modifications", AsyncOrderModifications),
            ("cost_report", AsyncCostReports),
            ("account_transactions", AsyncAccountTransactionsResource),
            ("marketstate", AsyncMarketstateResource),
            ("profile", AsyncProfile),
            ("health", AsyncHealth),
            ("transactions", AsyncTransactionsResource),
        ],
        ids=[
            "portfolios",
            "tradeability",
            "orders",
            "orders_v2",
            "positions",
            "order_modifications",
            "cost_report",
            "account_transactions",
            "marketstate",
            "profile",
            "health",
            "transactions",
        ],
    )
    def test_exposes_resource(self, prop: str, expected_type: type) -> None:
        client = AsyncSmartbrokerClient(
            base_url=BASE_URL,
            token_url=TOKEN_URL,
            api_key=API_KEY,
            client_id=CLIENT_ID,
        )
        assert isinstance(getattr(client, prop), expected_type)


class TestSmartbrokerClientAuth:
    """SmartbrokerClient delegates OAuth operations correctly."""

    def test_exchange_authorization_code_enables_api_calls(self) -> None:
        raw_httpx = cast(httpx.Client, mock(httpx.Client))
        when(raw_httpx).post(...).thenReturn(
            httpx.Response(200, json=_token_json()),
        )
        when(raw_httpx).request(...).thenReturn(
            httpx.Response(
                200,
                json=[_portfolio_json()],
                request=httpx.Request("GET", f"{BASE_URL}/v1/portfolios"),
            ),
        )

        client = SmartbrokerClient(
            base_url=BASE_URL,
            token_url=TOKEN_URL,
            api_key=API_KEY,
            client_id=CLIENT_ID,
            client_secret=CLIENT_SECRET,
            httpx_client=raw_httpx,
        )
        client.exchange_authorization_code(
            code="auth_code",
            redirect_uri="https://redirect.example.com",
            code_verifier="verifier123",
        )
        result = client.portfolios.get_portfolios()

        assert len(result) == 1
        assert isinstance(result[0], Portfolio)
        assert result[0].id == "P-100"

    def test_refresh_access_token(self) -> None:
        raw_httpx = cast(httpx.Client, mock(httpx.Client))
        when(raw_httpx).post(...).thenReturn(
            httpx.Response(200, json=_token_json()),
        )

        client = SmartbrokerClient(
            base_url=BASE_URL,
            token_url=TOKEN_URL,
            api_key=API_KEY,
            client_id=CLIENT_ID,
            client_secret=CLIENT_SECRET,
            httpx_client=raw_httpx,
        )
        client.exchange_authorization_code("code", "https://r.co", "v")
        token_response = client.refresh_access_token()

        assert token_response.access_token == "access_abc"


@pytest.mark.asyncio
class TestAsyncSmartbrokerClientAuth:
    """AsyncSmartbrokerClient delegates OAuth operations correctly."""

    async def test_exchange_authorization_code_enables_api_calls(self) -> None:
        raw_httpx = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw_httpx).post(...).thenReturn(
            async_future(httpx.Response(200, json=_token_json())),
        )
        when(raw_httpx).request(...).thenReturn(
            async_future(
                httpx.Response(
                    200,
                    json=[_portfolio_json()],
                    request=httpx.Request("GET", f"{BASE_URL}/v1/portfolios"),
                ),
            ),
        )

        client = AsyncSmartbrokerClient(
            base_url=BASE_URL,
            token_url=TOKEN_URL,
            api_key=API_KEY,
            client_id=CLIENT_ID,
            client_secret=CLIENT_SECRET,
            httpx_client=raw_httpx,
        )
        await client.exchange_authorization_code(
            code="auth_code",
            redirect_uri="https://redirect.example.com",
            code_verifier="verifier123",
        )
        result = await client.portfolios.get_portfolios()

        assert len(result) == 1
        assert result[0].id == "P-100"
