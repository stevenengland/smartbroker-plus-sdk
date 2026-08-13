"""Tests for the Orders resource."""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

from typing import AsyncIterator, Optional, cast

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_sdk._transport._two_factor_guard import (
    AsyncTwoFactorGuardedHttpTransport,
    TwoFactorGuardedHttpTransport,
)
from smartbroker_plus_sdk import (
    CalculatedOrder,
    CalculatedRealtimeOrder,
    CalculationRealtimeResponse,
    CalculationResponse,
    Order,
    OrderDirection,
    OrderDirectionFilter,
    OrderListFilters,
)
from smartbroker_plus_sdk import (
    OrderModel,
    OrderRequest,
    OrderStateScope,
    Orders,
    OrdersV2,
    RealtimeOrderRequest,
)
from smartbroker_plus_sdk.exceptions import TwoFactorError
from smartbroker_plus_sdk._resources._orders import Orders as OrdersResource
from smartbroker_plus_sdk._resources._orders_async import AsyncOrders
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)
from smartbroker_plus_sdk._transport._auth_policy import (
    ApiKeyBearerPolicy,
    AsyncApiKeyBearerPolicy,
)
from smartbroker_plus_sdk import (
    AssetQuotation,
    InstrumentType,
    OrderState,
    ValidityType,
)
from smartbroker_plus_sdk.trading import Orders as OrdersModel
from smartbroker_plus_sdk import (
    AsyncSmartbrokerClient,
    Paging,
    SmartbrokerClient,
)

_API_KEY = "key"
_BEARER = "tok"
_PORTFOLIO = "P-1"
_BASE_URL = "https://api.example.com"
_TOKEN_URL = "https://auth.example.com/realms/test/protocol/openid-connect/token"
_CREDENTIAL_LIFETIME_S = 300
_ORDER_NUMBER = "ORD-001"
_CREATE_PATH = f"/b2b/api/v1/portfolios/{_PORTFOLIO}/orders/create/basic"
_CREATE_REALTIME_PATH = f"/b2b/api/v1/portfolios/{_PORTFOLIO}/orders/create/realtime"
_CANCEL_PATH = f"/b2b/api/v1/portfolios/{_PORTFOLIO}/orders/{_ORDER_NUMBER}"


def _make_response(json_body: object) -> httpx.Response:
    return httpx.Response(
        200,
        json=json_body,
        request=httpx.Request("POST", "http://test/"),
    )


def _sync_create_resource(
    raw: httpx.Client,
    guard: TwoFactorGuardedHttpTransport,
) -> OrdersResource:
    return OrdersResource(
        HttpTransport(client=raw, auth=ApiKeyBearerPolicy(_API_KEY, _BEARER)),
        http_guard=guard,
    )


def _async_create_resource(
    raw: httpx.AsyncClient,
    guard: AsyncTwoFactorGuardedHttpTransport,
) -> AsyncOrders:
    return AsyncOrders(
        AsyncHttpTransport(client=raw, auth=AsyncApiKeyBearerPolicy(_API_KEY, _BEARER)),
        http_guard=guard,
    )


def _calculation_response_json() -> dict[str, object]:
    return {
        "orderData": {
            "orderType": "MARKET",
            "buyingPower": "10000.00",
            "isin": "US67066G1040",
            "securityIdentifier": "SEC-1",
            "depotNumber": "D-1",
            "accountNumberForPayment": "ACC-1",
            "exchange": "NAD",
            "transactionDirection": "BUY",
            "exanteRequestid": "req-abc",
            "validity": "GOOD_FOR_THE_DAY",
            "quotation": "UNIT",
            "custodyCountry": "DE",
            "tradeCurrency": "EUR",
            "numbers": 10.0,
        },
        "fees": [
            {
                "feeTypeLabel": "Transaction Fee",
                "feeInPaymentCurrency": "1.50",
            }
        ],
    }


def _calculation_realtime_response_json() -> dict[str, object]:
    return {
        "orderData": {
            "depotNumber": "D-1",
            "accountNumberForPayment": "ACC-1",
            "transactionDirection": "BUY",
            "isin": "US67066G1040",
            "securityIdentifier": "SEC-1",
            "custodyCountry": "DE",
            "exchange": "NAD",
            "tradeCurrency": "EUR",
            "exanteRequestid": "req-rt",
            "buyingPower": "10000.00",
            "transactionNumber": "TXN-1",
            "numbers": 5.0,
            "realtimePrice": 135.5,
            "quotation": "UNIT",
        },
        "fees": [],
    }


def _order_request_payload() -> dict[str, object]:
    return {
        "direction": "BUY",
        "isin": "US67066G1040",
        "exchange": "NAD",
        "model": "MARKET",
        "units": 10.0,
    }


def _realtime_request_payload() -> dict[str, object]:
    return {
        "direction": "BUY",
        "isin": "US67066G1040",
        "exchange": "NAD",
        "units": 5.0,
    }


def _basic_order_request() -> OrderRequest:
    return OrderRequest(
        direction=OrderDirection.BUY,
        isin="US67066G1040",
        exchange="NAD",
        model=OrderModel.MARKET,
        units=10.0,
    )


def _order_response_json() -> dict[str, object]:
    return {
        "id": 12345,
        "number": "ORD-001",
        "isin": "US67066G1040",
        "assetName": "NVIDIA Corp",
        "assetQuotation": "UNIT",
        "instrumentType": "SHARE",
        "direction": "BUY",
        "exchange": "NAD",
        "units": 10.0,
        "model": "MARKET",
        "status": "OPEN",
        "validityType": "GOOD_FOR_THE_DAY",
        "isCancellable": True,
        "isModifiable": True,
        "creationDateTime": "2026-04-04T10:00:00Z",
        "tradeCurrency": "EUR",
    }


def _calculated_order() -> CalculatedOrder:
    return CalculatedOrder.model_validate(_calculation_response_json()["orderData"])


def _calculated_order_body() -> dict[str, object]:
    return {
        "orderData": _calculation_response_json()["orderData"],
    }


def _calculated_realtime_order() -> CalculatedRealtimeOrder:
    return CalculatedRealtimeOrder.model_validate(
        _calculation_realtime_response_json()["orderData"]
    )


def _calculated_realtime_order_body(
    customer_id: Optional[str] = None,
) -> dict[str, object]:
    body: dict[str, object] = {
        "orderData": _calculation_realtime_response_json()["orderData"],
    }
    if customer_id is not None:
        body["customerId"] = customer_id
    return body


def _realtime_order_request() -> RealtimeOrderRequest:
    return RealtimeOrderRequest(
        direction=OrderDirection.BUY,
        isin="US67066G1040",
        exchange="NAD",
        units=5.0,
    )


def _orders_response_json() -> dict[str, object]:
    return {
        "items": [_order_response_json()],
        "size": 1,
        "total": 1,
    }


def _orders_v2_response_json() -> dict[str, object]:
    return {
        "items": [_order_response_json()],
        "size": 1,
        "total": 1,
        "partialExecutionSummaries": {"7654321": _order_response_json()},
    }


def _single_order_response_json() -> dict[str, object]:
    return {
        "items": [_order_response_json()],
        "size": 1,
    }


def _default_headers() -> dict[str, str]:
    return {"Authorization": "Bearer tok", "X-API-KEY": "key"}


def _sync_resource(raw: httpx.Client) -> OrdersResource:
    return OrdersResource(
        HttpTransport(client=raw, auth=ApiKeyBearerPolicy("key", "tok")),
        http_guard=mock(TwoFactorGuardedHttpTransport),
    )


def _async_resource(raw: httpx.AsyncClient) -> AsyncOrders:
    return AsyncOrders(
        AsyncHttpTransport(client=raw, auth=AsyncApiKeyBearerPolicy("key", "tok")),
        http_guard=mock(AsyncTwoFactorGuardedHttpTransport),
    )


class TestOrdersGetFacade:
    """Orders.get dispatches to portfolio- and account-scoped paths."""

    def test_get_portfolio_scope(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "GET",
            "/b2b/api/v1/portfolios/P-1/orders/ORD-001",
            headers=_default_headers(),
            json=None,
            params=None,
        ).thenReturn(_make_response(_single_order_response_json()))

        result = _sync_resource(raw).get("P-1", "ORD-001")

        assert isinstance(result, Orders)
        verify(raw).request(
            "GET",
            "/b2b/api/v1/portfolios/P-1/orders/ORD-001",
            headers=_default_headers(),
            json=None,
            params=None,
        )

    @pytest.mark.asyncio
    async def test_get_portfolio_scope_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(
            "GET",
            "/b2b/api/v1/portfolios/P-1/orders/ORD-001",
            headers=_default_headers(),
            json=None,
            params=None,
        ).thenReturn(_make_response(_single_order_response_json()))

        result = await _async_resource(raw).get("P-1", "ORD-001")
        assert isinstance(result, Orders)

    def test_get_issues_single_request_and_returns_parsed_order(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "GET",
            "/b2b/api/v1/portfolios/P-1/orders/ORD-001",
            headers=_default_headers(),
            json=None,
            params=None,
        ).thenReturn(_make_response(_single_order_response_json()))

        result = _sync_resource(raw).get("P-1", "ORD-001")

        verify(raw, times=1).request(
            "GET",
            "/b2b/api/v1/portfolios/P-1/orders/ORD-001",
            headers=_default_headers(),
            json=None,
            params=None,
        )
        assert result.items[0].isin == "US67066G1040"

    @pytest.mark.asyncio
    async def test_get_async_issues_single_request_and_returns_parsed_order(
        self,
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(
            "GET",
            "/b2b/api/v1/portfolios/P-1/orders/ORD-001",
            headers=_default_headers(),
            json=None,
            params=None,
        ).thenReturn(_make_response(_single_order_response_json()))

        result = await _async_resource(raw).get("P-1", "ORD-001")

        verify(raw, times=1).request(
            "GET",
            "/b2b/api/v1/portfolios/P-1/orders/ORD-001",
            headers=_default_headers(),
            json=None,
            params=None,
        )
        assert result.items[0].isin == "US67066G1040"


class TestOrdersListFacade:
    """Orders.list dispatches to v1 and v2 endpoints based on parameters."""

    def test_list_v1_portfolio_scope(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "GET",
            "/b2b/api/v1/portfolios/P-1/orders/open",
            headers=_default_headers(),
            json=None,
            params={"orderDirection": "ALL", "pageOffset": "1", "pageSize": "20"},
        ).thenReturn(_make_response(_orders_response_json()))

        result = _sync_resource(raw).list(
            "P-1",
            scope=OrderStateScope.OPEN,
            filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
        )

        assert isinstance(result, Orders)
        verify(raw).request(
            "GET",
            "/b2b/api/v1/portfolios/P-1/orders/open",
            headers=_default_headers(),
            json=None,
            params={"orderDirection": "ALL", "pageOffset": "1", "pageSize": "20"},
        )

    def test_list_v2_account_scope_returns_ordersv2(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "GET",
            "/b2b/api/v2/portfolios/P-1/account/ACC-9/orders/all",
            headers=_default_headers(),
            json=None,
            params={"orderDirection": "ALL", "pageOffset": "1", "pageSize": "20"},
        ).thenReturn(_make_response(_orders_v2_response_json()))

        result = _sync_resource(raw).list(
            "P-1",
            scope=OrderStateScope.ALL,
            filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
            account_number="ACC-9",
            include_partial_executions=True,
        )

        assert isinstance(result, OrdersV2)
        assert result.partial_execution_summaries is not None
        verify(raw).request(
            "GET",
            "/b2b/api/v2/portfolios/P-1/account/ACC-9/orders/all",
            headers=_default_headers(),
            json=None,
            params={"orderDirection": "ALL", "pageOffset": "1", "pageSize": "20"},
        )

    @pytest.mark.asyncio
    async def test_list_v2_account_scope_returns_ordersv2_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(
            "GET",
            "/b2b/api/v2/portfolios/P-1/account/ACC-9/orders/all",
            headers=_default_headers(),
            json=None,
            params={"orderDirection": "ALL", "pageOffset": "1", "pageSize": "20"},
        ).thenReturn(_make_response(_orders_v2_response_json()))

        result = await _async_resource(raw).list(
            "P-1",
            scope=OrderStateScope.ALL,
            filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
            account_number="ACC-9",
            include_partial_executions=True,
        )

        assert isinstance(result, OrdersV2)
        assert result.partial_execution_summaries is not None

    @pytest.mark.asyncio
    async def test_list_v1_portfolio_scope_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(
            "GET",
            "/b2b/api/v1/portfolios/P-1/orders/open",
            headers=_default_headers(),
            json=None,
            params={"orderDirection": "ALL", "pageOffset": "1", "pageSize": "20"},
        ).thenReturn(_make_response(_orders_response_json()))

        result = await _async_resource(raw).list(
            "P-1",
            scope=OrderStateScope.OPEN,
            filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
        )

        assert isinstance(result, Orders)


class TestOrdersCalculateFacade:
    """Orders.calculate and Orders.calculate_realtime dispatch via helpers."""

    def test_calculate_calls_basic_path_with_serialized_body(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "POST",
            "/b2b/api/v1/portfolios/P-1/orders/calculate/basic",
            headers=_default_headers(),
            json=_order_request_payload(),
            params=None,
        ).thenReturn(_make_response(_calculation_response_json()))

        result = _sync_resource(raw).calculate("P-1", _basic_order_request())

        assert isinstance(result, CalculationResponse)
        verify(raw).request(
            "POST",
            "/b2b/api/v1/portfolios/P-1/orders/calculate/basic",
            headers=_default_headers(),
            json=_order_request_payload(),
            params=None,
        )

    def test_calculate_realtime_calls_realtime_path(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "POST",
            "/b2b/api/v1/portfolios/P-1/orders/calculate/realtime",
            headers=_default_headers(),
            json=_realtime_request_payload(),
            params=None,
        ).thenReturn(_make_response(_calculation_realtime_response_json()))

        result = _sync_resource(raw).calculate_realtime(
            "P-1", _realtime_order_request()
        )
        assert isinstance(result, CalculationRealtimeResponse)

    @pytest.mark.asyncio
    async def test_calculate_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(
            "POST",
            "/b2b/api/v1/portfolios/P-1/orders/calculate/basic",
            headers=_default_headers(),
            json=_order_request_payload(),
            params=None,
        ).thenReturn(_make_response(_calculation_response_json()))

        result = await _async_resource(raw).calculate("P-1", _basic_order_request())
        assert isinstance(result, CalculationResponse)

    @pytest.mark.asyncio
    async def test_calculate_realtime_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(
            "POST",
            "/b2b/api/v1/portfolios/P-1/orders/calculate/realtime",
            headers=_default_headers(),
            json=_realtime_request_payload(),
            params=None,
        ).thenReturn(_make_response(_calculation_realtime_response_json()))

        result = await _async_resource(raw).calculate_realtime(
            "P-1", _realtime_order_request()
        )
        assert isinstance(result, CalculationRealtimeResponse)

    def test_calculate_realtime_sends_model_quote_in_payload(self) -> None:
        expected_payload = {**_realtime_request_payload(), "model": "QUOTE"}
        raw = mock(httpx.Client)
        when(raw).request(
            "POST",
            "/b2b/api/v1/portfolios/P-1/orders/calculate/realtime",
            headers=_default_headers(),
            json=expected_payload,
            params=None,
        ).thenReturn(_make_response(_calculation_realtime_response_json()))

        req = RealtimeOrderRequest(
            direction=OrderDirection.BUY,
            isin="US67066G1040",
            exchange="NAD",
            units=5.0,
            model=OrderModel.QUOTE,
        )
        result = _sync_resource(raw).calculate_realtime("P-1", req)

        assert isinstance(result, CalculationRealtimeResponse)
        verify(raw).request(
            "POST",
            "/b2b/api/v1/portfolios/P-1/orders/calculate/realtime",
            headers=_default_headers(),
            json=expected_payload,
            params=None,
        )

    @pytest.mark.asyncio
    async def test_calculate_realtime_async_sends_model_quote_in_payload(self) -> None:
        expected_payload = {**_realtime_request_payload(), "model": "QUOTE"}
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(
            "POST",
            "/b2b/api/v1/portfolios/P-1/orders/calculate/realtime",
            headers=_default_headers(),
            json=expected_payload,
            params=None,
        ).thenReturn(_make_response(_calculation_realtime_response_json()))

        req = RealtimeOrderRequest(
            direction=OrderDirection.BUY,
            isin="US67066G1040",
            exchange="NAD",
            units=5.0,
            model=OrderModel.QUOTE,
        )
        result = await _async_resource(raw).calculate_realtime("P-1", req)

        assert isinstance(result, CalculationRealtimeResponse)
        verify(raw).request(
            "POST",
            "/b2b/api/v1/portfolios/P-1/orders/calculate/realtime",
            headers=_default_headers(),
            json=expected_payload,
            params=None,
        )


class TestOrdersPlaceFacade:
    """Orders.place and Orders.place_realtime delegate to the 2FA guard."""

    def test_place_dispatches_via_guard(self) -> None:
        raw = mock(httpx.Client)
        guard = mock(TwoFactorGuardedHttpTransport)
        expected = Order.model_validate(_order_response_json())
        when(guard).request(...).thenReturn(expected)

        resource = _sync_create_resource(raw, guard)
        result = resource.place(_PORTFOLIO, _calculated_order())

        assert isinstance(result, Order)
        verify(guard).request(
            "POST",
            _CREATE_PATH,
            response_model=Order,
            json_body=_calculated_order_body(),
        )

    def test_place_realtime_includes_customer_id(self) -> None:
        raw = mock(httpx.Client)
        guard = mock(TwoFactorGuardedHttpTransport)
        when(guard).request(...).thenReturn(
            Order.model_validate(_order_response_json())
        )

        resource = _sync_create_resource(raw, guard)
        resource.place_realtime(
            _PORTFOLIO, _calculated_realtime_order(), customer_id="CUST-1"
        )

        verify(guard).request(
            "POST",
            _CREATE_REALTIME_PATH,
            response_model=Order,
            json_body=_calculated_realtime_order_body(customer_id="CUST-1"),
        )

    def test_place_propagates_two_factor_error(self) -> None:
        guard = mock(TwoFactorGuardedHttpTransport)
        when(guard).request(...).thenRaise(TwoFactorError("2FA approval timed out"))
        resource = _sync_create_resource(mock(httpx.Client), guard)
        with pytest.raises(TwoFactorError, match="timed out"):
            resource.place(_PORTFOLIO, _calculated_order())

    @pytest.mark.asyncio
    async def test_place_dispatches_via_guard_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        guard = mock(AsyncTwoFactorGuardedHttpTransport)
        expected = Order.model_validate(_order_response_json())
        when(guard).request(...).thenReturn(expected)

        resource = _async_create_resource(raw, guard)
        result = await resource.place(_PORTFOLIO, _calculated_order())
        assert isinstance(result, Order)
        verify(guard).request(
            "POST",
            _CREATE_PATH,
            response_model=Order,
            json_body=_calculated_order_body(),
        )

    @pytest.mark.asyncio
    async def test_place_realtime_async_includes_customer_id(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        guard = mock(AsyncTwoFactorGuardedHttpTransport)
        when(guard).request(...).thenReturn(
            Order.model_validate(_order_response_json())
        )

        resource = _async_create_resource(raw, guard)
        await resource.place_realtime(
            _PORTFOLIO, _calculated_realtime_order(), customer_id="CUST-1"
        )

        verify(guard).request(
            "POST",
            _CREATE_REALTIME_PATH,
            response_model=Order,
            json_body=_calculated_realtime_order_body(customer_id="CUST-1"),
        )


class TestOrdersCancelFacade:
    """Orders.cancel routes through the 2FA guard."""

    def test_cancel_dispatches_via_guard(self) -> None:
        raw = mock(httpx.Client)
        guard = mock(TwoFactorGuardedHttpTransport)
        when(guard).request_void(...).thenReturn(None)

        resource = _sync_create_resource(raw, guard)
        resource.cancel(_PORTFOLIO, _ORDER_NUMBER)

        verify(guard).request_void("DELETE", _CANCEL_PATH)

    def test_cancel_validates_order_number(self) -> None:
        guard = mock(TwoFactorGuardedHttpTransport)
        when(guard).request_void(...).thenReturn(None)
        resource = _sync_create_resource(mock(httpx.Client), guard)
        with pytest.raises(ValueError, match="invalid characters"):
            resource.cancel(_PORTFOLIO, "../evil")

    @pytest.mark.asyncio
    async def test_cancel_dispatches_via_guard_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        guard = mock(AsyncTwoFactorGuardedHttpTransport)
        when(guard).request_void(...).thenReturn(None)

        resource = _async_create_resource(raw, guard)
        await resource.cancel(_PORTFOLIO, _ORDER_NUMBER)

        verify(guard).request_void("DELETE", _CANCEL_PATH)


def _order_json(order_id: int) -> dict[str, object]:
    return {
        "id": order_id,
        "number": f"ORD{order_id:04d}",
        "isin": "US67066G1040",
        "assetName": "NVIDIA Corp",
        "assetQuotation": AssetQuotation.UNIT.value,
        "instrumentType": InstrumentType.SHARE.value,
        "direction": "BUY",
        "exchange": "NAD",
        "units": 10.0,
        "model": "MARKET",
        "status": OrderState.OPEN.value,
        "validityType": ValidityType.GOOD_FOR_THE_DAY.value,
        "isCancellable": True,
        "isModifiable": True,
        "creationDateTime": "2026-04-04T10:00:00Z",
        "tradeCurrency": "EUR",
    }


_request_cap = 50
_row_cursor_order_ids = [1, 2, 3, 4, 5, 6, 7]
_row_cursor_page_size = 3
_row_cursor_offsets = [1, 4, 7]


async def _drain_orders(iterator: AsyncIterator[Order]) -> list[Order]:
    return [order async for order in iterator]


class _RowCursorOrderPages:
    """Serve a fixture list the way the vendor does — ``pageOffset`` is a row.

    A stub that answers any offset with a canned page cannot fail against a
    broken walk, which is why the pre-fix suite stayed green. This one indexes
    the fixture list by the offset it is handed and records the sequence. It
    answers at the HTTP boundary, so the walk under test runs through the whole
    client stack rather than through a resource wired by the test.
    """

    def __init__(self, order_ids: list[int]) -> None:
        self._order_ids = order_ids
        self.offsets: list[int] = []

    def __call__(self, *args: object, **kwargs: object) -> httpx.Response:
        params = cast(dict[str, str], kwargs["params"])
        offset = int(params["pageOffset"])
        page_size = int(params["pageSize"])
        self.offsets.append(offset)
        if len(self.offsets) > _request_cap:
            raise AssertionError(f"iter_all did not terminate: {self.offsets}")
        window = self._order_ids[offset - 1 : offset - 1 + page_size]
        return _make_response(
            {
                "items": [_order_json(order_id) for order_id in window],
                "total": len(self._order_ids),
                "size": len(window),
            },
        )


class TestOrdersIterAllWalksARowCursor:
    """iter_all advances pageOffset by the page size, yielding each order once.

    The walk runs through ``SmartbrokerClient.orders``, so a break in the
    client's own wiring fails these tests too. The fixture list is deliberately
    not a multiple of the page size, so a walk that miscounts the final partial
    page shows up as a missing order rather than as a coincidentally correct
    total.
    """

    def _client_answering(self, pages: _RowCursorOrderPages) -> SmartbrokerClient:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).request(...).thenAnswer(pages)
        client = SmartbrokerClient(
            base_url=_BASE_URL,
            token_url=_TOKEN_URL,
            api_key=None,
            httpx_client=raw,
        )
        client.set_credentials(_BEARER, "refresh", _CREDENTIAL_LIFETIME_S)
        return client

    def _async_client_answering(
        self,
        pages: _RowCursorOrderPages,
    ) -> AsyncSmartbrokerClient:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenAnswer(pages)
        client = AsyncSmartbrokerClient(
            base_url=_BASE_URL,
            token_url=_TOKEN_URL,
            api_key=None,
            httpx_client=raw,
        )
        client.set_credentials(_BEARER, "refresh", _CREDENTIAL_LIFETIME_S)
        return client

    def test_emits_offsets_advancing_by_the_page_size(self) -> None:
        pages = _RowCursorOrderPages(_row_cursor_order_ids)
        client = self._client_answering(pages)

        list(
            client.orders.iter_all(
                _PORTFOLIO,
                scope=OrderStateScope.ALL,
                filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
                page_size=_row_cursor_page_size,
            )
        )

        assert pages.offsets == _row_cursor_offsets

    def test_yields_every_order_exactly_once(self) -> None:
        client = self._client_answering(_RowCursorOrderPages(_row_cursor_order_ids))

        collected = list(
            client.orders.iter_all(
                _PORTFOLIO,
                scope=OrderStateScope.ALL,
                filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
                page_size=_row_cursor_page_size,
            )
        )

        assert [order.id for order in collected] == _row_cursor_order_ids

    @pytest.mark.asyncio
    async def test_async_emits_offsets_advancing_by_the_page_size(self) -> None:
        pages = _RowCursorOrderPages(_row_cursor_order_ids)
        client = self._async_client_answering(pages)

        await _drain_orders(
            client.orders.iter_all(
                _PORTFOLIO,
                scope=OrderStateScope.ALL,
                filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
                page_size=_row_cursor_page_size,
            )
        )

        assert pages.offsets == _row_cursor_offsets

    @pytest.mark.asyncio
    async def test_async_yields_every_order_exactly_once(self) -> None:
        client = self._async_client_answering(
            _RowCursorOrderPages(_row_cursor_order_ids),
        )

        collected = await _drain_orders(
            client.orders.iter_all(
                _PORTFOLIO,
                scope=OrderStateScope.ALL,
                filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
                page_size=_row_cursor_page_size,
            )
        )

        assert [order.id for order in collected] == _row_cursor_order_ids


class TestOrdersIterAllFacade:
    """Orders.iter_all walks all pages until exhaustion."""

    def test_iter_all_walks_all_pages(self) -> None:
        http = cast(HttpTransport, mock(HttpTransport))
        guard = cast(TwoFactorGuardedHttpTransport, mock(TwoFactorGuardedHttpTransport))
        page1 = OrdersModel.model_validate(
            {"items": [_order_json(1), _order_json(2)], "total": 3, "size": 2},
        )
        page2 = OrdersModel.model_validate(
            {"items": [_order_json(3)], "total": 3, "size": 1},
        )
        when(http).request(...).thenReturn(page1).thenReturn(page2)
        resource = OrdersResource(http, guard)

        filters = OrderListFilters(order_direction=OrderDirectionFilter.ALL)
        collected = list(
            resource.iter_all(
                _PORTFOLIO, scope=OrderStateScope.ALL, filters=filters, page_size=2
            )
        )

        assert [o.id for o in collected] == [1, 2, 3]
        verify(http, times=2).request(...)

    def test_iter_all_rejects_preset_page_offset(self) -> None:
        http = cast(HttpTransport, mock(HttpTransport))
        guard = cast(TwoFactorGuardedHttpTransport, mock(TwoFactorGuardedHttpTransport))
        resource = OrdersResource(http, guard)
        filters = OrderListFilters(
            order_direction=OrderDirectionFilter.ALL, paging=Paging(page_offset=5)
        )

        with pytest.raises(ValueError, match="paging"):
            list(
                resource.iter_all(
                    _PORTFOLIO, scope=OrderStateScope.ALL, filters=filters
                )
            )

    def test_iter_all_rejects_preset_page_size(self) -> None:
        http = cast(HttpTransport, mock(HttpTransport))
        guard = cast(TwoFactorGuardedHttpTransport, mock(TwoFactorGuardedHttpTransport))
        resource = OrdersResource(http, guard)
        filters = OrderListFilters(
            order_direction=OrderDirectionFilter.ALL, paging=Paging(page_size=5)
        )

        with pytest.raises(ValueError, match="paging"):
            list(
                resource.iter_all(
                    _PORTFOLIO, scope=OrderStateScope.ALL, filters=filters
                )
            )

    @pytest.mark.asyncio
    async def test_async_iter_all_walks_all_pages(self) -> None:
        http = cast(AsyncHttpTransport, mock(AsyncHttpTransport))
        guard = cast(
            AsyncTwoFactorGuardedHttpTransport, mock(AsyncTwoFactorGuardedHttpTransport)
        )
        page1 = OrdersModel.model_validate(
            {"items": [_order_json(1), _order_json(2)], "total": 3, "size": 2},
        )
        page2 = OrdersModel.model_validate(
            {"items": [_order_json(3)], "total": 3, "size": 1},
        )
        when(http).request(...).thenReturn(page1).thenReturn(page2)
        resource = AsyncOrders(http, guard)

        collected = []
        filters = OrderListFilters(order_direction=OrderDirectionFilter.ALL)
        async for order in resource.iter_all(
            _PORTFOLIO, scope=OrderStateScope.ALL, filters=filters, page_size=2
        ):
            collected.append(order)

        assert [o.id for o in collected] == [1, 2, 3]
