"""Tests for SmartbrokerClient and AsyncSmartbrokerClient entry points."""

import warnings
from typing import Any, cast

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_sdk import AsyncSmartbrokerClient, SmartbrokerClient
from smartbroker_plus_sdk import DEFAULT_TIMEOUT_SECONDS
from smartbroker_plus_sdk import Portfolio
from smartbroker_plus_sdk._resources._portfolios import Portfolios
from smartbroker_plus_sdk._resources._portfolios_async import AsyncPortfolios
from smartbroker_plus_sdk._resources._order_modifications import OrderModifications
from smartbroker_plus_sdk._resources._order_modifications_async import (
    AsyncOrderModifications,
)
from smartbroker_plus_sdk._resources._orders import Orders
from smartbroker_plus_sdk._resources._orders_async import AsyncOrders
from smartbroker_plus_sdk._resources._positions import Positions
from smartbroker_plus_sdk._resources._positions_async import AsyncPositions
from smartbroker_plus_sdk._resources._account_transactions import AccountTransactions
from smartbroker_plus_sdk._resources._account_transactions_async import (
    AsyncAccountTransactions,
)
from smartbroker_plus_sdk._resources._cost_report import CostReports
from smartbroker_plus_sdk._resources._cost_report_async import AsyncCostReports
from smartbroker_plus_sdk._resources._tradeability import Tradeability
from smartbroker_plus_sdk._resources._tradeability_async import AsyncTradeability
from smartbroker_plus_sdk._resources._health import Health
from smartbroker_plus_sdk._resources._health_async import AsyncHealth
from smartbroker_plus_sdk._resources._marketstate import Marketstate
from smartbroker_plus_sdk._resources._marketstate_async import AsyncMarketstate
from smartbroker_plus_sdk._resources._profile import Profile
from smartbroker_plus_sdk._resources._profile_async import AsyncProfile
from smartbroker_plus_sdk._resources._transactions import TransactionsResource
from smartbroker_plus_sdk._resources._transactions_async import (
    AsyncTransactionsResource,
)

BASE_URL = "https://api.example.com"
TOKEN_URL = "https://auth.example.com/realms/test/protocol/openid-connect/token"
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


_SYNC_RESOURCES: list[tuple[str, type]] = [
    ("portfolios", Portfolios),
    ("tradeability", Tradeability),
    ("orders", Orders),
    ("positions", Positions),
    ("order_modifications", OrderModifications),
    ("cost_report", CostReports),
    ("account_transactions", AccountTransactions),
    ("marketstate", Marketstate),
    ("profile", Profile),
    ("health", Health),
    ("transactions", TransactionsResource),
]
_ASYNC_RESOURCES: list[tuple[str, type]] = [
    ("portfolios", AsyncPortfolios),
    ("tradeability", AsyncTradeability),
    ("orders", AsyncOrders),
    ("positions", AsyncPositions),
    ("order_modifications", AsyncOrderModifications),
    ("cost_report", AsyncCostReports),
    ("account_transactions", AsyncAccountTransactions),
    ("marketstate", AsyncMarketstate),
    ("profile", AsyncProfile),
    ("health", AsyncHealth),
    ("transactions", AsyncTransactionsResource),
]


@pytest.mark.parametrize(
    ("client_cls", "prop", "expected_type"),
    [pytest.param(SmartbrokerClient, p, t, id=f"sync-{p}") for p, t in _SYNC_RESOURCES]
    + [
        pytest.param(AsyncSmartbrokerClient, p, t, id=f"async-{p}")
        for p, t in _ASYNC_RESOURCES
    ],
)
def test_client_exposes_resource(
    client_cls: type[Any], prop: str, expected_type: type
) -> None:
    client = client_cls(
        base_url=BASE_URL, token_url=TOKEN_URL, api_key=None, client_id=CLIENT_ID
    )
    assert isinstance(getattr(client, prop), expected_type)


@pytest.mark.parametrize(
    "client_cls",
    [
        pytest.param(SmartbrokerClient, id="sync"),
        pytest.param(AsyncSmartbrokerClient, id="async"),
    ],
)
class TestClientConstruction:
    """Both client classes can be instantiated with required parameters."""

    def test_requires_base_url(self, client_cls: type[Any]) -> None:
        with pytest.raises(TypeError):
            client_cls(
                base_url="",
                token_url=TOKEN_URL,
                api_key=None,
                client_id=CLIENT_ID,
            )

    def test_constructs_with_required_params(self, client_cls: type[Any]) -> None:
        client = client_cls(
            base_url=BASE_URL,
            token_url=TOKEN_URL,
            api_key=None,
            client_id=CLIENT_ID,
            client_secret=CLIENT_SECRET,
        )
        assert client is not None

    def test_client_secret_is_optional(self, client_cls: type[Any]) -> None:
        client = client_cls(
            base_url=BASE_URL,
            token_url=TOKEN_URL,
            api_key=None,
            client_id=CLIENT_ID,
        )
        assert client is not None

    def test_internally_created_client_gets_the_sdk_default_timeout(
        self, client_cls: type[Any]
    ) -> None:
        """The internal httpx client must not inherit httpx's 5 s default.

        Several Smartbroker+ endpoints answer well past five seconds, so
        an unconfigured client would surface vendor latency as a
        ``ReadTimeout`` after exhausting every retry.
        """
        client = client_cls(
            base_url=BASE_URL,
            token_url=TOKEN_URL,
            api_key=None,
            client_id=CLIENT_ID,
        )
        assert client._httpx.timeout == httpx.Timeout(DEFAULT_TIMEOUT_SECONDS)

    def test_timeout_argument_overrides_the_default(
        self, client_cls: type[Any]
    ) -> None:
        client = client_cls(
            base_url=BASE_URL,
            token_url=TOKEN_URL,
            api_key=None,
            client_id=CLIENT_ID,
            timeout=90.0,
        )
        assert client._httpx.timeout == httpx.Timeout(90.0)

    def test_supplied_httpx_client_keeps_its_own_timeout(
        self, client_cls: type[Any]
    ) -> None:
        """A caller-owned client is used verbatim; its timeout is untouched."""
        supplied_cls = (
            httpx.Client if client_cls is SmartbrokerClient else httpx.AsyncClient
        )
        supplied = supplied_cls(base_url=BASE_URL, timeout=httpx.Timeout(1.5))

        client = client_cls(
            base_url=BASE_URL,
            token_url=TOKEN_URL,
            api_key=None,
            client_id=CLIENT_ID,
            httpx_client=supplied,
        )

        assert client._httpx.timeout == httpx.Timeout(1.5)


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
            api_key=None,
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
            api_key=None,
            client_id=CLIENT_ID,
            client_secret=CLIENT_SECRET,
            httpx_client=raw_httpx,
        )
        client.exchange_authorization_code("code", "https://r.co", "v")
        token_response = client.refresh_access_token()

        assert token_response.access_token == "access_abc"

    def test_get_valid_access_token_returns_token(self) -> None:
        raw_httpx = cast(httpx.Client, mock(httpx.Client))
        when(raw_httpx).post(...).thenReturn(
            httpx.Response(200, json=_token_json()),
        )

        client = SmartbrokerClient(
            base_url=BASE_URL,
            token_url=TOKEN_URL,
            api_key=None,
            client_id=CLIENT_ID,
            client_secret=CLIENT_SECRET,
            httpx_client=raw_httpx,
        )
        client.exchange_authorization_code("code", "https://r.co", "v")
        token = client.get_valid_access_token()

        assert token == "access_abc"

    def test_logout_clears_tokens(self) -> None:
        raw_httpx = cast(httpx.Client, mock(httpx.Client))
        when(raw_httpx).post(...).thenReturn(
            httpx.Response(200, json=_token_json()),
        )
        when(raw_httpx).post(
            f"{TOKEN_URL.rsplit('/', 1)[0]}/logout",
            headers=...,
            data=...,
        ).thenReturn(httpx.Response(204))

        client = SmartbrokerClient(
            base_url=BASE_URL,
            token_url=TOKEN_URL,
            api_key=None,
            client_id=CLIENT_ID,
            client_secret=CLIENT_SECRET,
            httpx_client=raw_httpx,
        )
        client.exchange_authorization_code("code", "https://r.co", "v")
        client.logout()

    def test_register_credentials_hook_receives_new_credentials(self) -> None:
        raw_httpx = cast(httpx.Client, mock(httpx.Client))
        when(raw_httpx).post(...).thenReturn(
            httpx.Response(200, json=_token_json()),
        )
        received: list[tuple[str, str, float]] = []

        client = SmartbrokerClient(
            base_url=BASE_URL,
            token_url=TOKEN_URL,
            api_key=None,
            client_id=CLIENT_ID,
            client_secret=CLIENT_SECRET,
            httpx_client=raw_httpx,
        )
        client.register_credentials_hook(
            lambda access, refresh, expires: received.append(
                (access, refresh, expires)
            ),
        )
        client.exchange_authorization_code("code", "https://r.co", "v")

        assert received == [("access_abc", "refresh_xyz", 300)]


@pytest.mark.asyncio
class TestAsyncSmartbrokerClientAuth:
    """AsyncSmartbrokerClient delegates OAuth operations correctly."""

    async def test_exchange_authorization_code_enables_api_calls(self) -> None:
        raw_httpx = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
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

        client = AsyncSmartbrokerClient(
            base_url=BASE_URL,
            token_url=TOKEN_URL,
            api_key=None,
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

    async def test_refresh_access_token(self) -> None:
        raw_httpx = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw_httpx).post(...).thenReturn(
            httpx.Response(200, json=_token_json()),
        )

        client = AsyncSmartbrokerClient(
            base_url=BASE_URL,
            token_url=TOKEN_URL,
            api_key=None,
            client_id=CLIENT_ID,
            client_secret=CLIENT_SECRET,
            httpx_client=raw_httpx,
        )
        await client.exchange_authorization_code("code", "https://r.co", "v")
        token_response = await client.refresh_access_token()

        assert token_response.access_token == "access_abc"

    async def test_get_valid_access_token_returns_token(self) -> None:
        raw_httpx = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw_httpx).post(...).thenReturn(
            httpx.Response(200, json=_token_json()),
        )

        client = AsyncSmartbrokerClient(
            base_url=BASE_URL,
            token_url=TOKEN_URL,
            api_key=None,
            client_id=CLIENT_ID,
            client_secret=CLIENT_SECRET,
            httpx_client=raw_httpx,
        )
        await client.exchange_authorization_code("code", "https://r.co", "v")
        token = await client.get_valid_access_token()

        assert token == "access_abc"

    async def test_logout_clears_tokens(self) -> None:
        raw_httpx = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw_httpx).post(...).thenReturn(
            httpx.Response(200, json=_token_json()),
        )
        when(raw_httpx).post(
            f"{TOKEN_URL.rsplit('/', 1)[0]}/logout",
            headers=...,
            data=...,
        ).thenReturn(httpx.Response(204))

        client = AsyncSmartbrokerClient(
            base_url=BASE_URL,
            token_url=TOKEN_URL,
            api_key=None,
            client_id=CLIENT_ID,
            client_secret=CLIENT_SECRET,
            httpx_client=raw_httpx,
        )
        await client.exchange_authorization_code("code", "https://r.co", "v")
        await client.logout()

    async def test_register_credentials_hook_receives_new_credentials(self) -> None:
        raw_httpx = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw_httpx).post(...).thenReturn(
            httpx.Response(200, json=_token_json()),
        )
        received: list[tuple[str, str, float]] = []

        client = AsyncSmartbrokerClient(
            base_url=BASE_URL,
            token_url=TOKEN_URL,
            api_key=None,
            client_id=CLIENT_ID,
            client_secret=CLIENT_SECRET,
            httpx_client=raw_httpx,
        )
        client.register_credentials_hook(
            lambda access, refresh, expires: received.append(
                (access, refresh, expires)
            ),
        )
        await client.exchange_authorization_code("code", "https://r.co", "v")

        assert received == [("access_abc", "refresh_xyz", 300)]


_PORTFOLIOS_PATH = "/b2b/api/v1/portfolios"
_BEARER_ONLY_HEADERS = {"Authorization": "Bearer access_abc"}


class TestApiKeyNoneSync:
    """SmartbrokerClient with api_key=None sends no X-API-KEY header."""

    def test_api_key_none_omits_x_api_key_header(self) -> None:
        raw_httpx = cast(httpx.Client, mock(httpx.Client))
        when(raw_httpx).request(...).thenReturn(
            httpx.Response(
                200,
                json=[_portfolio_json()],
                request=httpx.Request("GET", f"{BASE_URL}{_PORTFOLIOS_PATH}"),
            ),
        )

        client = SmartbrokerClient(
            base_url=BASE_URL,
            token_url=TOKEN_URL,
            api_key=None,
            client_id=CLIENT_ID,
            httpx_client=raw_httpx,
        )
        client.set_credentials(
            access_token="access_abc",
            refresh_token="refresh_xyz",
            expires_in=300,
        )
        client.portfolios.get_portfolios()

        verify(raw_httpx).request(
            "GET",
            _PORTFOLIOS_PATH,
            headers=_BEARER_ONLY_HEADERS,
            json=None,
            params=None,
        )


@pytest.mark.asyncio
class TestApiKeyNoneAsync:
    """AsyncSmartbrokerClient with api_key=None sends no X-API-KEY header."""

    async def test_api_key_none_omits_x_api_key_header(self) -> None:
        raw_httpx = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw_httpx).request(...).thenReturn(
            httpx.Response(
                200,
                json=[_portfolio_json()],
                request=httpx.Request("GET", f"{BASE_URL}{_PORTFOLIOS_PATH}"),
            ),
        )

        client = AsyncSmartbrokerClient(
            base_url=BASE_URL,
            token_url=TOKEN_URL,
            api_key=None,
            client_id=CLIENT_ID,
            httpx_client=raw_httpx,
        )
        client.set_credentials(
            access_token="access_abc",
            refresh_token="refresh_xyz",
            expires_in=300,
        )
        await client.portfolios.get_portfolios()

        verify(raw_httpx).request(
            "GET",
            _PORTFOLIOS_PATH,
            headers=_BEARER_ONLY_HEADERS,
            json=None,
            params=None,
        )


_REMOVAL_RELEASE_PHRASE = "next major release"


class TestApiKeyDeprecation:
    """The api_key parameter is soft-deprecated: accepted, warns, never sent."""

    @pytest.mark.parametrize("client_cls", [SmartbrokerClient, AsyncSmartbrokerClient])
    def test_non_empty_api_key_emits_deprecation_warning(
        self, client_cls: type[Any]
    ) -> None:
        with pytest.warns(DeprecationWarning, match=_REMOVAL_RELEASE_PHRASE):
            client_cls(
                base_url=BASE_URL,
                token_url=TOKEN_URL,
                api_key="legacy-key",
                client_id=CLIENT_ID,
            )

    @pytest.mark.parametrize(
        ("client_cls", "api_key"),
        [
            (SmartbrokerClient, None),
            (SmartbrokerClient, ""),
            (AsyncSmartbrokerClient, None),
            (AsyncSmartbrokerClient, ""),
        ],
    )
    def test_unset_api_key_does_not_warn(
        self, client_cls: type[Any], api_key: str | None
    ) -> None:
        with warnings.catch_warnings():
            warnings.simplefilter("error", DeprecationWarning)
            client_cls(
                base_url=BASE_URL,
                token_url=TOKEN_URL,
                api_key=api_key,
                client_id=CLIENT_ID,
            )


class TestApiKeyNeverSentSync:
    """SmartbrokerClient never sends X-API-KEY, even with a non-empty key."""

    def test_set_api_key_omits_x_api_key_header(self) -> None:
        raw_httpx = cast(httpx.Client, mock(httpx.Client))
        when(raw_httpx).request(...).thenReturn(
            httpx.Response(
                200,
                json=[_portfolio_json()],
                request=httpx.Request("GET", f"{BASE_URL}{_PORTFOLIOS_PATH}"),
            ),
        )

        with pytest.warns(DeprecationWarning):
            client = SmartbrokerClient(
                base_url=BASE_URL,
                token_url=TOKEN_URL,
                api_key="legacy-key",
                client_id=CLIENT_ID,
                httpx_client=raw_httpx,
            )
        client.set_credentials(
            access_token="access_abc",
            refresh_token="refresh_xyz",
            expires_in=300,
        )
        client.portfolios.get_portfolios()

        verify(raw_httpx).request(
            "GET",
            _PORTFOLIOS_PATH,
            headers=_BEARER_ONLY_HEADERS,
            json=None,
            params=None,
        )


@pytest.mark.asyncio
class TestApiKeyNeverSentAsync:
    """AsyncSmartbrokerClient never sends X-API-KEY, even with a non-empty key."""

    async def test_set_api_key_omits_x_api_key_header(self) -> None:
        raw_httpx = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw_httpx).request(...).thenReturn(
            httpx.Response(
                200,
                json=[_portfolio_json()],
                request=httpx.Request("GET", f"{BASE_URL}{_PORTFOLIOS_PATH}"),
            ),
        )

        with pytest.warns(DeprecationWarning):
            client = AsyncSmartbrokerClient(
                base_url=BASE_URL,
                token_url=TOKEN_URL,
                api_key="legacy-key",
                client_id=CLIENT_ID,
                httpx_client=raw_httpx,
            )
        client.set_credentials(
            access_token="access_abc",
            refresh_token="refresh_xyz",
            expires_in=300,
        )
        await client.portfolios.get_portfolios()

        verify(raw_httpx).request(
            "GET",
            _PORTFOLIOS_PATH,
            headers=_BEARER_ONLY_HEADERS,
            json=None,
            params=None,
        )
