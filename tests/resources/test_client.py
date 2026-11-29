"""Tests for SmartbrokerClient and AsyncSmartbrokerClient entry points."""

import inspect
from collections.abc import Callable
from typing import Any, cast

import httpx
import pytest
from mockito import when

from smartbroker_plus_sdk import (
    DEFAULT_TIMEOUT_SECONDS,
    AsyncSmartbrokerClient,
    Portfolio,
    SmartbrokerClient,
)
from tests._fake_broker import (
    FakeBroker,
)
from tests._public_client import (
    async_wire_client,
    wire_client,
)
from tests._wire_shapes import (
    account_numbers_json,
    order_json,
    portfolio_json,
)

BASE_URL = "https://api.example.com"
TOKEN_URL = "https://auth.example.com/realms/test/protocol/openid-connect/token"
CLIENT_ID = "test-client-id"
CLIENT_SECRET = "test-secret"

_PORTFOLIO = "P-1"
_ACCOUNT = "ACC-1"
_ORDER = "ORD-1"
_ISIN = "US67066G1040"
_EXANTE = "exante-1"
_B2B = "/b2b/api/v1"
_HEALTH_PATH = f"{_B2B}/health"
_PORTFOLIOS_PATH = f"{_B2B}/portfolios"
_BEARER_ONLY_HEADERS = {"authorization": "Bearer access_abc"}


def _portfolio_json() -> dict[str, object]:
    return portfolio_json(id="P-100")


_Call = Callable[[Any], object]
_EMPTY_PAGE = {"items": [], "size": 0, "total": 0}
_SESSION_LIFETIME_SECONDS = 30 * 24 * 60 * 60

# One representative call per client property: the property is wired when
# that call reaches its endpoint and its answer parses.
_RESOURCE_CALLS: list[tuple[str, _Call, str, object]] = [
    (
        "portfolios",
        lambda c: c.portfolios.get_portfolios(),
        _PORTFOLIOS_PATH,
        [_portfolio_json()],
    ),
    (
        "tradeability",
        lambda c: c.tradeability.check_tradeability(_PORTFOLIO, _ISIN),
        f"/b2b/api/v2/portfolios/{_PORTFOLIO}/tradeability/{_ISIN}",
        {},
    ),
    (
        "orders",
        lambda c: c.orders.get(_PORTFOLIO, _ORDER),
        f"{_B2B}/portfolios/{_PORTFOLIO}/orders/{_ORDER}",
        _EMPTY_PAGE,
    ),
    (
        "positions",
        lambda c: c.positions.get_positions(_PORTFOLIO),
        f"{_B2B}/portfolios/{_PORTFOLIO}/positions",
        _EMPTY_PAGE,
    ),
    (
        "order_modifications",
        lambda c: c.order_modifications.get_modification_properties(
            _PORTFOLIO,
            _ORDER,
        ),
        f"{_B2B}/portfolios/{_PORTFOLIO}/orders/{_ORDER}/modification-properties",
        {
            "orderData": order_json(number=_ORDER),
            "currentValues": {},
            "capabilities": {},
        },
    ),
    (
        "cost_report",
        lambda c: c.cost_report.get_cost_estimation(_PORTFOLIO, _EXANTE),
        f"{_B2B}/portfolios/{_PORTFOLIO}/orders/costreport/{_EXANTE}",
        {},
    ),
    (
        "account_transactions",
        lambda c: c.account_transactions.get_account_transactions_v2(
            _PORTFOLIO,
            _ACCOUNT,
        ),
        f"/b2b/api/v2/portfolios/{_PORTFOLIO}/account/{_ACCOUNT}/transactions",
        {"accountTransactionList": []},
    ),
    (
        "marketstate",
        lambda c: c.marketstate.get_crypto_prices(_ISIN),
        f"{_B2B}/marketstate",
        {},
    ),
    (
        "profile",
        lambda c: c.profile.get_account_numbers(),
        f"{_B2B}/profiles/me/account-numbers",
        account_numbers_json(),
    ),
    ("health", lambda c: c.health.check(), f"{_B2B}/health", {}),
    (
        "exchange_mapping",
        lambda c: c.exchange_mapping.list(),
        "/trading/api/v1/exchangeMappingList",
        {"exchangeMappingEntries": []},
    ),
]
_RESOURCE_PARAMS = [
    pytest.param(call, path, body, id=prop)
    for prop, call, path, body in _RESOURCE_CALLS
]


@pytest.mark.parametrize(("call", "path", "body"), _RESOURCE_PARAMS)
def test_sync_client_property_reaches_its_endpoint(
    call: _Call, path: str, body: object
) -> None:
    broker = FakeBroker()
    broker.on("GET", path, json=body)

    call(wire_client(broker))

    assert [request.url.path for request in broker.requests] == [path]


@pytest.mark.asyncio
@pytest.mark.parametrize(("call", "path", "body"), _RESOURCE_PARAMS)
async def test_async_client_property_reaches_its_endpoint(
    call: _Call, path: str, body: object
) -> None:
    broker = FakeBroker()
    broker.on("GET", path, json=body)

    await cast(Any, call(async_wire_client(broker)))

    assert [request.url.path for request in broker.requests] == [path]


@pytest.mark.parametrize("prop", [resource[0] for resource in _RESOURCE_CALLS])
def test_async_client_methods_never_block(prop: str) -> None:
    """Each public method is awaited, or iterated with ``async for``."""
    client = AsyncSmartbrokerClient(BASE_URL, TOKEN_URL, client_id=CLIENT_ID)
    methods = [
        member
        for name, member in inspect.getmembers(getattr(client, prop), inspect.ismethod)
        if not name.startswith("_")
    ]

    assert methods
    assert all(
        inspect.iscoroutinefunction(method) or inspect.isasyncgenfunction(method)
        for method in methods
    )


def _sync_timeout_seen(client: SmartbrokerClient) -> dict[str, Any]:
    """Send one call through the internally created transport; return its timeout."""
    seen: list[httpx.Request] = []

    def _answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={}, request=request)

    when(httpx.HTTPTransport).handle_request(...).thenAnswer(_answer)
    client.set_credentials("tok", "refresh", 300)
    client.health.check()
    return cast(dict[str, Any], seen[0].extensions["timeout"])


async def _async_timeout_seen(client: AsyncSmartbrokerClient) -> dict[str, Any]:
    """Send one call through the internally created transport; return its timeout."""
    seen: list[httpx.Request] = []

    async def _answer(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={}, request=request)

    when(httpx.AsyncHTTPTransport).handle_async_request(...).thenAnswer(_answer)
    client.set_credentials("tok", "refresh", 300)
    await client.health.check()
    return cast(dict[str, Any], seen[0].extensions["timeout"])


class TestRequestTimeout:
    """The timeout a request travels with, as the transport receives it.

    The internally created client must not inherit httpx's 5 s default:
    several Smartbroker+ endpoints answer well past five seconds, so an
    unconfigured client would surface vendor latency as a ``ReadTimeout``
    after exhausting every retry.
    """

    def test_internally_created_client_sends_the_sdk_default(self) -> None:
        client = SmartbrokerClient(BASE_URL, TOKEN_URL, client_id=CLIENT_ID)

        timeout = _sync_timeout_seen(client)

        assert timeout == httpx.Timeout(DEFAULT_TIMEOUT_SECONDS).as_dict()

    @pytest.mark.asyncio
    async def test_async_internally_created_client_sends_the_sdk_default(
        self,
    ) -> None:
        client = AsyncSmartbrokerClient(BASE_URL, TOKEN_URL, client_id=CLIENT_ID)

        timeout = await _async_timeout_seen(client)

        assert timeout == httpx.Timeout(DEFAULT_TIMEOUT_SECONDS).as_dict()

    def test_timeout_argument_overrides_the_default(self) -> None:
        client = SmartbrokerClient(
            BASE_URL, TOKEN_URL, client_id=CLIENT_ID, timeout=90.0
        )

        timeout = _sync_timeout_seen(client)

        assert timeout == httpx.Timeout(90.0).as_dict()

    @pytest.mark.asyncio
    async def test_async_timeout_argument_overrides_the_default(self) -> None:
        client = AsyncSmartbrokerClient(
            BASE_URL, TOKEN_URL, client_id=CLIENT_ID, timeout=90.0
        )

        timeout = await _async_timeout_seen(client)

        assert timeout == httpx.Timeout(90.0).as_dict()

    def test_supplied_httpx_client_keeps_its_own_timeout(self) -> None:
        """A caller-owned client is used verbatim; its timeout is untouched."""
        broker = FakeBroker()
        broker.on("GET", _HEALTH_PATH, json={})
        supplied = httpx.Client(
            base_url=BASE_URL,
            timeout=httpx.Timeout(1.5),
            transport=httpx.MockTransport(broker),
        )
        client = SmartbrokerClient(
            BASE_URL, TOKEN_URL, client_id=CLIENT_ID, httpx_client=supplied
        )
        client.set_credentials("tok", "refresh", 300)

        client.health.check()

        assert broker.requests[0].extensions["timeout"] == (
            httpx.Timeout(1.5).as_dict()
        )

    @pytest.mark.asyncio
    async def test_async_supplied_httpx_client_keeps_its_own_timeout(self) -> None:
        """A caller-owned client is used verbatim; its timeout is untouched."""
        broker = FakeBroker()
        broker.on("GET", _HEALTH_PATH, json={})
        supplied = httpx.AsyncClient(
            base_url=BASE_URL,
            timeout=httpx.Timeout(1.5),
            transport=httpx.MockTransport(broker),
        )
        client = AsyncSmartbrokerClient(
            BASE_URL, TOKEN_URL, client_id=CLIENT_ID, httpx_client=supplied
        )
        client.set_credentials("tok", "refresh", 300)

        await client.health.check()

        assert broker.requests[0].extensions["timeout"] == (
            httpx.Timeout(1.5).as_dict()
        )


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
                client_id=CLIENT_ID,
            )

    def test_constructs_with_required_params(self, client_cls: type[Any]) -> None:
        client = client_cls(
            base_url=BASE_URL,
            token_url=TOKEN_URL,
            client_id=CLIENT_ID,
            client_secret=CLIENT_SECRET,
        )
        assert client is not None

    def test_client_secret_is_optional(self, client_cls: type[Any]) -> None:
        client = client_cls(
            base_url=BASE_URL,
            token_url=TOKEN_URL,
            client_id=CLIENT_ID,
        )
        assert client is not None


def _signed_out(broker: FakeBroker) -> SmartbrokerClient:
    """A client holding no tokens yet, over ``broker``."""
    return SmartbrokerClient(
        base_url=BASE_URL,
        token_url=TOKEN_URL,
        client_id=CLIENT_ID,
        client_secret=CLIENT_SECRET,
        httpx_client=httpx.Client(
            base_url=BASE_URL, transport=httpx.MockTransport(broker)
        ),
    )


def _async_signed_out(broker: FakeBroker) -> AsyncSmartbrokerClient:
    """An async client holding no tokens yet, over ``broker``."""
    return AsyncSmartbrokerClient(
        base_url=BASE_URL,
        token_url=TOKEN_URL,
        client_id=CLIENT_ID,
        client_secret=CLIENT_SECRET,
        httpx_client=httpx.AsyncClient(
            base_url=BASE_URL, transport=httpx.MockTransport(broker)
        ),
    )


class TestSmartbrokerClientAuth:
    """SmartbrokerClient delegates OAuth operations correctly."""

    def test_exchange_authorization_code_enables_api_calls(self) -> None:
        broker = FakeBroker()
        portfolios = broker.on("GET", _PORTFOLIOS_PATH, json=[_portfolio_json()])
        client = _signed_out(broker)

        client.exchange_authorization_code(
            code="auth_code",
            redirect_uri="https://redirect.example.com",
            code_verifier="verifier123",
        )
        result = client.portfolios.get_portfolios()

        assert len(result) == 1
        assert isinstance(result[0], Portfolio)
        assert result[0].id == "P-100"
        assert portfolios.requests[0].headers["Authorization"] == (
            f"Bearer {broker.oauth.latest.access_token}"
        )

    def test_refresh_access_token(self) -> None:
        broker = FakeBroker()
        client = _signed_out(broker)

        client.exchange_authorization_code("code", "https://r.co", "v")
        token_response = client.refresh_access_token()

        assert token_response.access_token == broker.oauth.latest.access_token
        assert [tokens.grant_type for tokens in broker.oauth.issued] == [
            "authorization_code",
            "refresh_token",
        ]

    def test_get_valid_access_token_returns_token(self) -> None:
        broker = FakeBroker()
        client = _signed_out(broker)

        client.exchange_authorization_code("code", "https://r.co", "v")
        token = client.get_valid_access_token()

        assert token == broker.oauth.latest.access_token

    def test_logout_clears_tokens(self) -> None:
        broker = FakeBroker()
        client = _signed_out(broker)

        client.exchange_authorization_code("code", "https://r.co", "v")
        client.logout()

        assert len(broker.oauth.logout_requests) == 1

    def test_register_credentials_hook_receives_new_credentials(self) -> None:
        broker = FakeBroker()
        received: list[tuple[str, str, float]] = []
        client = _signed_out(broker)
        client.register_credentials_hook(
            lambda access, refresh, expires: received.append(
                (access, refresh, expires)
            ),
        )

        client.exchange_authorization_code("code", "https://r.co", "v")

        issued = broker.oauth.latest
        assert received == [(issued.access_token, issued.refresh_token, 300)]

    def test_the_hook_sees_the_session_end_of_the_pair_it_receives(self) -> None:
        broker = FakeBroker()
        broker.oauth.refresh_expires_in = _SESSION_LIFETIME_SECONDS
        seen: list[float | None] = []
        client = _signed_out(broker)
        client.register_credentials_hook(
            lambda *_: seen.append(client.refresh_expires_at),
        )

        client.exchange_authorization_code("code", "https://r.co", "v")

        assert seen == [client.refresh_expires_at]
        assert seen[0] is not None


@pytest.mark.asyncio
class TestAsyncSmartbrokerClientAuth:
    """AsyncSmartbrokerClient delegates OAuth operations correctly."""

    async def test_exchange_authorization_code_enables_api_calls(self) -> None:
        broker = FakeBroker()
        portfolios = broker.on("GET", _PORTFOLIOS_PATH, json=[_portfolio_json()])
        client = _async_signed_out(broker)

        await client.exchange_authorization_code(
            code="auth_code",
            redirect_uri="https://redirect.example.com",
            code_verifier="verifier123",
        )
        result = await client.portfolios.get_portfolios()

        assert len(result) == 1
        assert result[0].id == "P-100"
        assert portfolios.requests[0].headers["Authorization"] == (
            f"Bearer {broker.oauth.latest.access_token}"
        )

    async def test_refresh_access_token(self) -> None:
        broker = FakeBroker()
        client = _async_signed_out(broker)

        await client.exchange_authorization_code("code", "https://r.co", "v")
        token_response = await client.refresh_access_token()

        assert token_response.access_token == broker.oauth.latest.access_token
        assert [tokens.grant_type for tokens in broker.oauth.issued] == [
            "authorization_code",
            "refresh_token",
        ]

    async def test_get_valid_access_token_returns_token(self) -> None:
        broker = FakeBroker()
        client = _async_signed_out(broker)

        await client.exchange_authorization_code("code", "https://r.co", "v")
        token = await client.get_valid_access_token()

        assert token == broker.oauth.latest.access_token

    async def test_logout_clears_tokens(self) -> None:
        broker = FakeBroker()
        client = _async_signed_out(broker)

        await client.exchange_authorization_code("code", "https://r.co", "v")
        await client.logout()

        assert len(broker.oauth.logout_requests) == 1

    async def test_register_credentials_hook_receives_new_credentials(self) -> None:
        broker = FakeBroker()
        received: list[tuple[str, str, float]] = []
        client = _async_signed_out(broker)
        client.register_credentials_hook(
            lambda access, refresh, expires: received.append(
                (access, refresh, expires)
            ),
        )

        await client.exchange_authorization_code("code", "https://r.co", "v")

        issued = broker.oauth.latest
        assert received == [(issued.access_token, issued.refresh_token, 300)]

    async def test_the_hook_sees_the_session_end_of_the_pair_it_receives(
        self,
    ) -> None:
        broker = FakeBroker()
        broker.oauth.refresh_expires_in = _SESSION_LIFETIME_SECONDS
        seen: list[float | None] = []
        client = _async_signed_out(broker)
        client.register_credentials_hook(
            lambda *_: seen.append(client.refresh_expires_at),
        )

        await client.exchange_authorization_code("code", "https://r.co", "v")

        assert seen == [client.refresh_expires_at]
        assert seen[0] is not None


def _sdk_headers(request: httpx.Request) -> dict[str, str]:
    """The request's headers, less every one a bare ``httpx`` client sends."""
    with httpx.Client() as bare:
        httpx_own = {*bare.headers.keys(), "host"}
    return {
        name: value for name, value in request.headers.items() if name not in httpx_own
    }


class TestBearerOnlyHeadersSync:
    """SmartbrokerClient authenticates every call with the bearer alone."""

    def test_sends_only_the_authorization_header(self) -> None:
        broker = FakeBroker()
        broker.on("GET", _PORTFOLIOS_PATH, json=[_portfolio_json()])
        client = _signed_out(broker)
        client.set_credentials(
            access_token="access_abc",
            refresh_token="refresh_xyz",
            expires_in=300,
        )

        client.portfolios.get_portfolios()

        assert len(broker.requests) == 1
        request = broker.requests[0]
        assert (request.method, request.url.path, request.url.query) == (
            "GET",
            _PORTFOLIOS_PATH,
            b"",
        )
        assert request.content == b""
        assert _sdk_headers(request) == _BEARER_ONLY_HEADERS


@pytest.mark.asyncio
class TestBearerOnlyHeadersAsync:
    """AsyncSmartbrokerClient authenticates every call with the bearer alone."""

    async def test_sends_only_the_authorization_header(self) -> None:
        broker = FakeBroker()
        broker.on("GET", _PORTFOLIOS_PATH, json=[_portfolio_json()])
        client = _async_signed_out(broker)
        client.set_credentials(
            access_token="access_abc",
            refresh_token="refresh_xyz",
            expires_in=300,
        )

        await client.portfolios.get_portfolios()

        assert len(broker.requests) == 1
        request = broker.requests[0]
        assert (request.method, request.url.path, request.url.query) == (
            "GET",
            _PORTFOLIOS_PATH,
            b"",
        )
        assert request.content == b""
        assert _sdk_headers(request) == _BEARER_ONLY_HEADERS


@pytest.mark.parametrize("client_cls", [SmartbrokerClient, AsyncSmartbrokerClient])
class TestConstructorSignature:
    """Everything after token_url is keyword-only, and api_key is gone."""

    def test_rejects_a_positional_argument_after_token_url(
        self, client_cls: type[Any]
    ) -> None:
        with pytest.raises(TypeError, match="positional"):
            client_cls(BASE_URL, TOKEN_URL, CLIENT_ID)

    def test_rejects_api_key(self, client_cls: type[Any]) -> None:
        with pytest.raises(TypeError, match="api_key"):
            client_cls(
                base_url=BASE_URL,
                token_url=TOKEN_URL,
                api_key="legacy-key",
                client_id=CLIENT_ID,
            )

    def test_accepts_base_and_token_url_positionally(
        self, client_cls: type[Any]
    ) -> None:
        client = client_cls(BASE_URL, TOKEN_URL, client_id=CLIENT_ID)
        assert client is not None
