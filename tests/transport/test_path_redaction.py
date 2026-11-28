"""Request paths in a ``NetworkError`` message are reduced to their endpoint shape.

An exception message is user-facing output, and a resource path interpolates
the identifiers the project rules forbid exposing — portfolio ids, account
numbers, ISINs, order numbers. When a send fails before any response exists,
the message names the request by method and redacted path: every segment that
is not a literal the SDK's own path builders emit reads ``{id}``.

A GET that fails this way is replayed unless the failure is deterministic, so
the GET cases fail with ``UnsupportedProtocol`` to keep to one attempt; the
message is built by the same translation either way.
"""

import httpx
import pytest

from smartbroker_plus_sdk import (
    ModificationValues,
    NetworkError,
    Order,
    OrderListFilters,
    RealtimeOrderRequest,
    SmartbrokerClient,
)
from smartbroker_plus_sdk.trading import (
    CalculatedModificationValues,
    CalculatedOrder,
    ModificationCalculationRequest,
    ModificationRequest,
    OrderDirection,
    OrderDirectionFilter,
    OrderModel,
    OrderStateScope,
)
from tests._fake_broker import (
    FakeBroker,
)
from tests._public_client import (
    BASE_URL,
    REFRESH_TOKEN,
    TOKEN_URL,
)
from tests._wire_shapes import (
    calculated_order_json,
    order_json,
)
from tests.transport._wire import (
    FLAVOURS,
    HEALTH_PATH,
    PORTFOLIO_ID,
    Call,
    client_for,
    expire_bearer,
    order_request,
    settle,
)

_ACCOUNT_NUMBER = "DE0001234567"  # pragma: allowlist secret
_ISIN = "US67066G1040"
_ORDER_NUMBER = "ORD-4711"
_UNSUPPORTED = httpx.UnsupportedProtocol("unsupported")
_CONNECT_FAILED = httpx.ConnectError("connect failed")
_IDENTIFIERS = (PORTFOLIO_ID, _ACCOUNT_NUMBER, _ISIN, _ORDER_NUMBER, "4711")


def _calculated_order() -> CalculatedOrder:
    return CalculatedOrder.model_validate(calculated_order_json())


def _realtime_order_request() -> RealtimeOrderRequest:
    return RealtimeOrderRequest(
        direction=OrderDirection.BUY, isin=_ISIN, exchange="GAT", units=1.0
    )


def _open_order() -> Order:
    return Order.model_validate(
        order_json(
            id=4711,
            number=_ORDER_NUMBER,
            isin=_ISIN,
            exchange="NAD",
            model="LIMIT",
            limit=42.5,
        )
    )


def _modification_request() -> ModificationRequest:
    return ModificationRequest(
        order_data=_open_order(),
        calculated=CalculatedModificationValues.model_validate(
            {"model": "LIMIT", "limit": 45.0, "exanteRequestid": "req-mod-1"}
        ),
        modification_values=ModificationValues(model=OrderModel.LIMIT, limit=45.0),
    )


def _list_orders(scope: OrderStateScope, **scoping: object) -> Call:
    filters = OrderListFilters(order_direction=OrderDirectionFilter.ALL)
    return lambda client: client.orders.list(
        PORTFOLIO_ID, scope=scope, filters=filters, **scoping
    )


_SHAPES = [
    pytest.param(
        lambda client: client.positions.get_positions_for_account(
            PORTFOLIO_ID, _ACCOUNT_NUMBER
        ),
        "GET /b2b/api/v1/portfolios/{id}/account/{id}/positions",
        id="positions",
    ),
    pytest.param(
        lambda client: client.positions.get_positions_for_account(
            "portfolio-id", "ACC-1"
        ),
        "GET /b2b/api/v1/portfolios/{id}/account/{id}/positions",
        id="word-shaped-identifiers",
    ),
    pytest.param(
        lambda client: client.orders.get_by_internal_id(PORTFOLIO_ID, 4711),
        "GET /b2b/api/v1/portfolios/{id}/orders/byid/{id}",
        id="order-by-internal-id",
    ),
    pytest.param(
        lambda client: client.orders.get(
            PORTFOLIO_ID, _ORDER_NUMBER, account_number=_ACCOUNT_NUMBER
        ),
        "GET /b2b/api/v1/portfolios/{id}/account/{id}/orders/{id}",
        id="order-by-number-for-account",
    ),
    pytest.param(
        lambda client: client.order_modifications.get_modification_properties(
            PORTFOLIO_ID, _ORDER_NUMBER
        ),
        "GET /b2b/api/v1/portfolios/{id}/orders/{id}/modification-properties",
        id="modification-properties",
    ),
    pytest.param(
        lambda client: client.order_modifications.get_modification_history(
            PORTFOLIO_ID, _ORDER_NUMBER
        ),
        "GET /b2b/api/v1/portfolios/{id}/orders/{id}/modification-history",
        id="modification-history",
    ),
    pytest.param(
        lambda client: client.cost_report.get_cost_estimation(PORTFOLIO_ID, "exante-1"),
        "GET /b2b/api/v1/portfolios/{id}/orders/costreport/{id}",
        id="cost-report",
    ),
    pytest.param(
        lambda client: client.tradeability.check_tradeability(
            PORTFOLIO_ID, _ISIN, account_id=_ACCOUNT_NUMBER
        ),
        "GET /b2b/api/v2/portfolios/{id}/account/{id}/tradeability/{id}",
        id="tradeability",
    ),
    pytest.param(
        lambda client: client.account_transactions.get_account_transactions(
            PORTFOLIO_ID, _ACCOUNT_NUMBER
        ),
        "GET /b2b/api/v1/portfolios/{id}/accounttransactions/{id}",
        id="account-transactions-v1",
        marks=pytest.mark.filterwarnings("ignore::DeprecationWarning"),
    ),
    pytest.param(
        lambda client: client.account_transactions.get_account_transactions_v2(
            PORTFOLIO_ID, _ACCOUNT_NUMBER
        ),
        "GET /b2b/api/v2/portfolios/{id}/account/{id}/transactions",
        id="account-transactions-v2",
    ),
    pytest.param(
        lambda client: client.profile.get_account_numbers(),
        "GET /b2b/api/v1/profiles/me/account-numbers",
        id="no-identifiers",
    ),
    pytest.param(
        lambda client: client.health.check(),
        "GET /b2b/api/v1/health",
        id="health",
    ),
    pytest.param(
        lambda client: client.marketstate.get_crypto_prices(_ISIN),
        "GET /b2b/api/v1/marketstate",
        id="marketstate",
    ),
    pytest.param(
        lambda client: client.exchange_mapping.list(),
        "GET /trading/api/v1/exchangeMappingList",
        id="camel-case-literal",
    ),
]

_UNREPLAYED_SHAPES = [
    pytest.param(
        lambda client: client.orders.calculate(PORTFOLIO_ID, order_request()),
        "POST /b2b/api/v1/portfolios/{id}/orders/calculate/basic",
        id="order-calculate",
    ),
    pytest.param(
        lambda client: client.orders.calculate_realtime(
            PORTFOLIO_ID, _realtime_order_request()
        ),
        "POST /b2b/api/v1/portfolios/{id}/orders/calculate/realtime",
        id="order-calculate-realtime",
    ),
    pytest.param(
        lambda client: client.orders.place(PORTFOLIO_ID, _calculated_order()),
        "POST /b2b/api/v1/portfolios/{id}/orders/create/basic",
        id="order-place",
    ),
    pytest.param(
        lambda client: client.order_modifications.calculate_modification(
            PORTFOLIO_ID,
            _ORDER_NUMBER,
            ModificationCalculationRequest(order_data=_open_order(), limit=45.0),
        ),
        "POST /b2b/api/v1/portfolios/{id}/orders/{id}/calculate-modification",
        id="calculate-modification",
    ),
    pytest.param(
        lambda client: client.order_modifications.modify_order(
            PORTFOLIO_ID, _ORDER_NUMBER, _modification_request()
        ),
        "POST /b2b/api/v1/portfolios/{id}/orders/{id}/modify",
        id="modify-order",
    ),
    pytest.param(
        lambda client: client.orders.cancel(PORTFOLIO_ID, _ORDER_NUMBER),
        "DELETE /b2b/api/v1/portfolios/{id}/orders/{id}",
        id="order-cancel",
    ),
]


async def _network_error(
    flavour: str, call: Call, raised: Exception, shape: str
) -> str:
    """The message of the failure ``raised`` at the endpoint of ``shape``.

    The redacted shape doubles as the route: each ``{id}`` matches the one
    path segment the call fills with an identifier.
    """
    method, path = shape.split(" ", 1)
    broker = FakeBroker()
    broker.on(method, path, raises=raised)
    with pytest.raises(NetworkError) as exc_info:
        await settle(call(client_for(flavour, broker)))
    return str(exc_info.value)


def _assert_redacted(message: str, expected: str) -> None:
    assert message.startswith(f"{expected} failed: ")
    for identifier in _IDENTIFIERS:
        assert identifier not in message


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", FLAVOURS)
class TestResourcePaths:
    """Every resource path shape keeps its literals and loses its identifiers."""

    @pytest.mark.parametrize(("call", "expected"), _SHAPES)
    async def test_a_get_names_its_endpoint_shape(
        self, flavour: str, call: Call, expected: str
    ) -> None:
        message = await _network_error(flavour, call, _UNSUPPORTED, expected)

        _assert_redacted(message, expected)

    @pytest.mark.parametrize(("call", "expected"), _UNREPLAYED_SHAPES)
    async def test_an_unreplayed_method_names_its_endpoint_shape(
        self, flavour: str, call: Call, expected: str
    ) -> None:
        message = await _network_error(flavour, call, _CONNECT_FAILED, expected)

        _assert_redacted(message, expected)

    @pytest.mark.parametrize(
        "scope", list(OrderStateScope), ids=[scope.value for scope in OrderStateScope]
    )
    @pytest.mark.parametrize(
        ("scoping", "prefix"),
        [
            pytest.param({}, "/b2b/api/v1/portfolios/{id}", id="v1"),
            pytest.param(
                {"account_number": _ACCOUNT_NUMBER, "include_partial_executions": True},
                "/b2b/api/v2/portfolios/{id}/account/{id}",
                id="v2-for-account",
            ),
        ],
    )
    async def test_keeps_every_orders_list_scope(
        self,
        flavour: str,
        scope: OrderStateScope,
        scoping: dict[str, object],
        prefix: str,
    ) -> None:
        """A closed enum is a literal the path builders emit, not an identifier.

        Pinned against the enum rather than a fixed list so that adding a
        scope fails here instead of silently reducing the orders-list
        endpoint to the shape of get-order-by-number.
        """
        expected = f"GET {prefix}/orders/{scope.value}"

        message = await _network_error(
            flavour, _list_orders(scope, **scoping), _UNSUPPORTED, expected
        )

        _assert_redacted(message, expected)


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", FLAVOURS)
class TestTokenEndpointPath:
    """A refresh that cannot reach the token endpoint names its shape too.

    The OAuth client posts to the absolute token URL. Only its path survives —
    the host is dropped rather than redacted — and the realm, which identifies
    the customer, is redacted while the endpoint around it is kept.
    """

    async def test_keeps_the_keycloak_endpoint_shape_of_an_absolute_url(
        self, flavour: str
    ) -> None:
        broker = FakeBroker()
        broker.on("GET", HEALTH_PATH, json={})
        broker.on("POST", httpx.URL(TOKEN_URL).path, raises=_CONNECT_FAILED)
        client = client_for(flavour, broker)
        expire_bearer(client)

        with pytest.raises(NetworkError) as exc_info:
            await settle(client.health.check())

        message = str(exc_info.value)
        assert message == (
            "POST /realms/{id}/protocol/openid-connect/token failed: connect failed"
        )


class TestUnparseableUrl:
    """Redaction is total: a URL the parser rejects is redacted whole."""

    def test_an_unparseable_token_url_does_not_replace_the_failure(self) -> None:
        broker = FakeBroker()
        broker.on("GET", HEALTH_PATH, json={})
        raw = httpx.Client(base_url=BASE_URL, transport=httpx.MockTransport(broker))
        client = SmartbrokerClient(BASE_URL, "http://[::1", httpx_client=raw)
        client.set_credentials("expired", REFRESH_TOKEN, 0)

        with pytest.raises(NetworkError) as exc_info:
            client.health.check()

        assert str(exc_info.value).startswith("POST {id} failed: ")
        assert isinstance(exc_info.value.__cause__, httpx.InvalidURL)
