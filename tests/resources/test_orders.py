"""Tests for the Orders resource."""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

import inspect
from datetime import date
from typing import Optional, cast

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_api._transport._two_factor_guard import (
    AsyncTwoFactorGuardedHttpTransport,
    TwoFactorGuardedHttpTransport,
)
from smartbroker_plus_api import (
    CalculatedOrder,
    CalculatedRealtimeOrder,
    CalculationRealtimeResponse,
    CalculationResponse,
    Order,
    OrderDirection,
    OrderDirectionFilter,
    OrderListFilters,
)
from smartbroker_plus_api import (
    OrderModel,
    OrderRequest,
    OrderState,
    Orders,
    RealtimeOrderRequest,
    SortDirection,
)
from smartbroker_plus_api.exceptions import (
    BuyingPowerExceededError,
    InsufficientBalanceError,
    NotFoundError,
    OrderRejectedError,
    TwoFactorError,
)
from smartbroker_plus_api._resources._orders import (
    AsyncOrders,
    Orders as OrdersResource,
    _mask_id,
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

_API_KEY = "key"
_BEARER = "tok"
_PORTFOLIO = "P-1"
_ORDER_NUMBER = "ORD-001"
_CREATE_PATH = f"/v1/portfolios/{_PORTFOLIO}/orders/create/basic"
_CREATE_REALTIME_PATH = f"/v1/portfolios/{_PORTFOLIO}/orders/create/realtime"
_CANCEL_PATH = f"/v1/portfolios/{_PORTFOLIO}/orders/{_ORDER_NUMBER}"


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


@pytest.mark.asyncio
class TestOrdersCalculate:
    """Orders resource calls transport with correct paths and bodies."""

    def test_calculate_order_calls_correct_path_and_body(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "POST",
            "/v1/portfolios/P-1/orders/calculate/basic",
            headers={"Authorization": "Bearer tok", "X-API-KEY": "key"},
            json=_order_request_payload(),
            params=None,
        ).thenReturn(_make_response(_calculation_response_json()))

        resource = OrdersResource(
            HttpTransport(client=raw, auth=ApiKeyBearerPolicy("key", "tok")),
            http_guard=mock(TwoFactorGuardedHttpTransport),
        )
        resource.calculate_order("P-1", _basic_order_request())

        verify(raw).request(
            "POST",
            "/v1/portfolios/P-1/orders/calculate/basic",
            headers={"Authorization": "Bearer tok", "X-API-KEY": "key"},
            json=_order_request_payload(),
            params=None,
        )

    def test_calculate_order_returns_typed_model(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(...).thenReturn(_make_response(_calculation_response_json()))
        http = HttpTransport(client=raw, auth=ApiKeyBearerPolicy("key", "tok"))

        result = OrdersResource(
            http, http_guard=mock(TwoFactorGuardedHttpTransport)
        ).calculate_order("P-1", _basic_order_request())
        assert isinstance(result, CalculationResponse)
        assert result.order_data.isin == "US67066G1040"
        assert len(result.fees) == 1

    def test_calculate_realtime_order_calls_correct_path(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "POST",
            "/v1/portfolios/P-1/orders/calculate/realtime",
            headers={"Authorization": "Bearer tok", "X-API-KEY": "key"},
            json=_realtime_request_payload(),
            params=None,
        ).thenReturn(_make_response(_calculation_realtime_response_json()))

        resource = OrdersResource(
            HttpTransport(client=raw, auth=ApiKeyBearerPolicy("key", "tok")),
            http_guard=mock(TwoFactorGuardedHttpTransport),
        )
        resource.calculate_realtime_order("P-1", _realtime_order_request())

        verify(raw).request(
            "POST",
            "/v1/portfolios/P-1/orders/calculate/realtime",
            headers={"Authorization": "Bearer tok", "X-API-KEY": "key"},
            json=_realtime_request_payload(),
            params=None,
        )

    def test_calculate_realtime_order_returns_typed_model(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(...).thenReturn(
            _make_response(_calculation_realtime_response_json())
        )
        http = HttpTransport(client=raw, auth=ApiKeyBearerPolicy("key", "tok"))

        result = OrdersResource(
            http, http_guard=mock(TwoFactorGuardedHttpTransport)
        ).calculate_realtime_order(
            "P-1",
            _realtime_order_request(),
        )
        assert isinstance(result, CalculationRealtimeResponse)
        assert result.order_data.isin == "US67066G1040"

    async def test_calculate_order_calls_correct_path_and_body_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(
            "POST",
            "/v1/portfolios/P-1/orders/calculate/basic",
            headers={"Authorization": "Bearer tok", "X-API-KEY": "key"},
            json=_order_request_payload(),
            params=None,
        ).thenReturn(async_future(_make_response(_calculation_response_json())))

        resource = AsyncOrders(
            AsyncHttpTransport(client=raw, auth=AsyncApiKeyBearerPolicy("key", "tok")),
            http_guard=mock(AsyncTwoFactorGuardedHttpTransport),
        )
        await resource.calculate_order("P-1", _basic_order_request())

        verify(raw).request(
            "POST",
            "/v1/portfolios/P-1/orders/calculate/basic",
            headers={"Authorization": "Bearer tok", "X-API-KEY": "key"},
            json=_order_request_payload(),
            params=None,
        )

    async def test_calculate_order_returns_typed_model_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(
            async_future(_make_response(_calculation_response_json()))
        )
        http = AsyncHttpTransport(
            client=raw, auth=AsyncApiKeyBearerPolicy("key", "tok")
        )

        result = await AsyncOrders(
            http, http_guard=mock(AsyncTwoFactorGuardedHttpTransport)
        ).calculate_order(
            "P-1",
            _basic_order_request(),
        )
        assert isinstance(result, CalculationResponse)
        assert result.order_data.isin == "US67066G1040"

    async def test_calculate_realtime_order_calls_correct_path_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(
            "POST",
            "/v1/portfolios/P-1/orders/calculate/realtime",
            headers={"Authorization": "Bearer tok", "X-API-KEY": "key"},
            json=_realtime_request_payload(),
            params=None,
        ).thenReturn(
            async_future(_make_response(_calculation_realtime_response_json()))
        )

        resource = AsyncOrders(
            AsyncHttpTransport(client=raw, auth=AsyncApiKeyBearerPolicy("key", "tok")),
            http_guard=mock(AsyncTwoFactorGuardedHttpTransport),
        )
        await resource.calculate_realtime_order("P-1", _realtime_order_request())

        verify(raw).request(
            "POST",
            "/v1/portfolios/P-1/orders/calculate/realtime",
            headers={"Authorization": "Bearer tok", "X-API-KEY": "key"},
            json=_realtime_request_payload(),
            params=None,
        )

    async def test_calculate_realtime_order_returns_typed_model_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(
            async_future(_make_response(_calculation_realtime_response_json()))
        )
        http = AsyncHttpTransport(
            client=raw, auth=AsyncApiKeyBearerPolicy("key", "tok")
        )

        result = await AsyncOrders(
            http, http_guard=mock(AsyncTwoFactorGuardedHttpTransport)
        ).calculate_realtime_order(
            "P-1",
            _realtime_order_request(),
        )
        assert isinstance(result, CalculationRealtimeResponse)
        assert result.order_data.isin == "US67066G1040"


@pytest.mark.asyncio
class TestCreateBasicOrder:
    """create_basic_order delegates to the 2FA guard."""

    def test_creates_order_via_guard(self) -> None:
        raw = mock(httpx.Client)
        guard = mock(TwoFactorGuardedHttpTransport)
        expected = Order.model_validate(_order_response_json())
        when(guard).request(...).thenReturn(expected)

        resource = _sync_create_resource(raw, guard)
        result = resource.create_basic_order(_PORTFOLIO, _calculated_order())

        assert isinstance(result, Order)
        assert result.id == 12345
        verify(guard).request(
            "POST",
            _CREATE_PATH,
            response_model=Order,
            json_body=_calculated_order_body(),
        )

    async def test_creates_order_via_guard_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        guard = mock(AsyncTwoFactorGuardedHttpTransport)
        expected = Order.model_validate(_order_response_json())
        when(guard).request(...).thenReturn(async_future(expected))

        resource = _async_create_resource(raw, guard)
        result = await resource.create_basic_order(_PORTFOLIO, _calculated_order())

        assert isinstance(result, Order)
        assert result.id == 12345
        verify(guard).request(
            "POST",
            _CREATE_PATH,
            response_model=Order,
            json_body=_calculated_order_body(),
        )


@pytest.mark.asyncio
class TestCreateRealtimeOrder:
    """create_realtime_order delegates to the 2FA guard."""

    def test_creates_order_via_guard(self) -> None:
        raw = mock(httpx.Client)
        guard = mock(TwoFactorGuardedHttpTransport)
        when(guard).request(...).thenReturn(
            Order.model_validate(_order_response_json())
        )

        resource = _sync_create_resource(raw, guard)
        result = resource.create_realtime_order(
            _PORTFOLIO, _calculated_realtime_order()
        )

        assert isinstance(result, Order)
        verify(guard).request(
            "POST",
            _CREATE_REALTIME_PATH,
            response_model=Order,
            json_body=_calculated_realtime_order_body(),
        )

    def test_includes_customer_id_when_provided(self) -> None:
        raw = mock(httpx.Client)
        guard = mock(TwoFactorGuardedHttpTransport)
        when(guard).request(...).thenReturn(
            Order.model_validate(_order_response_json())
        )

        resource = _sync_create_resource(raw, guard)
        resource.create_realtime_order(
            _PORTFOLIO, _calculated_realtime_order(), customer_id="CUST-1"
        )

        verify(guard).request(
            "POST",
            _CREATE_REALTIME_PATH,
            response_model=Order,
            json_body=_calculated_realtime_order_body(customer_id="CUST-1"),
        )

    async def test_creates_order_via_guard_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        guard = mock(AsyncTwoFactorGuardedHttpTransport)
        when(guard).request(...).thenReturn(
            async_future(Order.model_validate(_order_response_json()))
        )

        resource = _async_create_resource(raw, guard)
        result = await resource.create_realtime_order(
            _PORTFOLIO, _calculated_realtime_order()
        )

        assert isinstance(result, Order)
        verify(guard).request(
            "POST",
            _CREATE_REALTIME_PATH,
            response_model=Order,
            json_body=_calculated_realtime_order_body(),
        )

    async def test_includes_customer_id_when_provided_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        guard = mock(AsyncTwoFactorGuardedHttpTransport)
        when(guard).request(...).thenReturn(
            async_future(Order.model_validate(_order_response_json()))
        )

        resource = _async_create_resource(raw, guard)
        await resource.create_realtime_order(
            _PORTFOLIO, _calculated_realtime_order(), customer_id="CUST-1"
        )

        verify(guard).request(
            "POST",
            _CREATE_REALTIME_PATH,
            response_model=Order,
            json_body=_calculated_realtime_order_body(customer_id="CUST-1"),
        )


# ---------------------------------------------------------------------------
# Shared create-order error scenarios (basic + realtime)
# ---------------------------------------------------------------------------

_SYNC_CREATE_VARIANTS = (
    pytest.param(
        _CREATE_PATH,
        _calculated_order_body,
        lambda r: r.create_basic_order(_PORTFOLIO, _calculated_order()),
        id="basic",
    ),
    pytest.param(
        _CREATE_REALTIME_PATH,
        _calculated_realtime_order_body,
        lambda r: r.create_realtime_order(_PORTFOLIO, _calculated_realtime_order()),
        id="realtime",
    ),
)


class TestCreateOrderSyncErrors:
    """Shared error scenarios for sync create_basic_order and create_realtime_order."""

    @pytest.mark.parametrize(("path", "body_fn", "call"), _SYNC_CREATE_VARIANTS)
    def test_2fa_failure_propagates(self, path, body_fn, call) -> None:
        guard = mock(TwoFactorGuardedHttpTransport)
        when(guard).request(...).thenRaise(TwoFactorError("2FA approval timed out"))
        resource = _sync_create_resource(mock(httpx.Client), guard)
        with pytest.raises(TwoFactorError, match="timed out"):
            call(resource)

    @pytest.mark.parametrize(("path", "body_fn", "call"), _SYNC_CREATE_VARIANTS)
    @pytest.mark.parametrize(
        ("expected_exception",),
        [
            (OrderRejectedError,),
            (InsufficientBalanceError,),
            (BuyingPowerExceededError,),
        ],
    )
    def test_vendor_rejection_raises_domain_exception(
        self, path, body_fn, call, expected_exception
    ) -> None:
        guard = mock(TwoFactorGuardedHttpTransport)
        when(guard).request(...).thenRaise(expected_exception("rejected"))
        resource = _sync_create_resource(mock(httpx.Client), guard)
        with pytest.raises(expected_exception):
            call(resource)


@pytest.mark.asyncio
class TestCreateOrderAsyncErrors:
    """Shared error scenarios for async create_basic_order and create_realtime_order."""

    @pytest.mark.parametrize(("path", "body_fn", "call"), _SYNC_CREATE_VARIANTS)
    async def test_2fa_failure_propagates(self, path, body_fn, call) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        guard = mock(AsyncTwoFactorGuardedHttpTransport)
        when(guard).request(...).thenRaise(TwoFactorError("2FA approval timed out"))

        resource = _async_create_resource(raw, guard)
        with pytest.raises(TwoFactorError, match="timed out"):
            await call(resource)

    @pytest.mark.parametrize(("path", "body_fn", "call"), _SYNC_CREATE_VARIANTS)
    @pytest.mark.parametrize(
        ("expected_exception",),
        [
            (OrderRejectedError,),
            (InsufficientBalanceError,),
            (BuyingPowerExceededError,),
        ],
    )
    async def test_vendor_rejection_raises_domain_exception(
        self, path, body_fn, call, expected_exception
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        guard = mock(AsyncTwoFactorGuardedHttpTransport)
        when(guard).request(...).thenRaise(expected_exception("rejected"))
        resource = _async_create_resource(raw, guard)
        with pytest.raises(expected_exception):
            await call(resource)


@pytest.mark.asyncio
class TestCancelOrder:
    """cancel_order delegates to the 2FA guard."""

    def test_cancels_order_with_2fa_token_header(self) -> None:
        raw = mock(httpx.Client)
        guard = mock(TwoFactorGuardedHttpTransport)
        when(guard).request_void(...).thenReturn(None)

        resource = _sync_create_resource(raw, guard)
        resource.cancel_order(_PORTFOLIO, _ORDER_NUMBER)

        verify(guard).request_void("DELETE", _CANCEL_PATH)

    def test_2fa_failure_propagates(self) -> None:
        raw = mock(httpx.Client)
        guard = mock(TwoFactorGuardedHttpTransport)
        when(guard).request_void(...).thenRaise(
            TwoFactorError("2FA approval timed out")
        )

        resource = _sync_create_resource(raw, guard)
        with pytest.raises(TwoFactorError, match="timed out"):
            resource.cancel_order(_PORTFOLIO, _ORDER_NUMBER)

    def test_not_found_raises(self) -> None:
        raw = mock(httpx.Client)
        guard = mock(TwoFactorGuardedHttpTransport)
        when(guard).request_void(...).thenRaise(NotFoundError("not found"))

        resource = _sync_create_resource(raw, guard)
        with pytest.raises(NotFoundError):
            resource.cancel_order(_PORTFOLIO, _ORDER_NUMBER)

    def test_validates_order_number(self) -> None:
        guard = mock(TwoFactorGuardedHttpTransport)
        when(guard).request_void(...).thenReturn(None)
        resource = _sync_create_resource(mock(httpx.Client), guard)
        with pytest.raises(ValueError, match="invalid characters"):
            resource.cancel_order(_PORTFOLIO, "../evil")

    async def test_cancels_order_with_2fa_token_header_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        guard = mock(AsyncTwoFactorGuardedHttpTransport)
        when(guard).request_void(...).thenReturn(async_future(None))

        resource = _async_create_resource(raw, guard)
        await resource.cancel_order(_PORTFOLIO, _ORDER_NUMBER)

        verify(guard).request_void("DELETE", _CANCEL_PATH)

    async def test_2fa_failure_propagates_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        guard = mock(AsyncTwoFactorGuardedHttpTransport)
        when(guard).request_void(...).thenRaise(
            TwoFactorError("2FA approval timed out")
        )

        resource = _async_create_resource(raw, guard)
        with pytest.raises(TwoFactorError, match="timed out"):
            await resource.cancel_order(_PORTFOLIO, _ORDER_NUMBER)

    async def test_not_found_raises_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        guard = mock(AsyncTwoFactorGuardedHttpTransport)
        when(guard).request_void(...).thenRaise(NotFoundError("not found"))

        resource = _async_create_resource(raw, guard)
        with pytest.raises(NotFoundError):
            await resource.cancel_order(_PORTFOLIO, _ORDER_NUMBER)

    async def test_validates_order_number_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        guard = mock(AsyncTwoFactorGuardedHttpTransport)
        when(guard).request_void(...).thenReturn(async_future(None))
        resource = _async_create_resource(raw, guard)
        with pytest.raises(ValueError, match="invalid characters"):
            await resource.cancel_order(_PORTFOLIO, "../evil")


# ---------------------------------------------------------------------------
# Path safety
# ---------------------------------------------------------------------------


class TestPortfolioIdPathSafety:
    """Portfolio ID is validated before path interpolation."""

    @pytest.mark.parametrize(
        "bad_id",
        [
            "../admin",
            "P-1/../../secret",
            "P 1",
            "",
            "P\x001",
        ],
    )
    def test_rejects_malicious_portfolio_id(self, bad_id: str) -> None:
        from smartbroker_plus_api._resources._validation import validate_path_segment

        with pytest.raises(ValueError, match="invalid characters"):
            validate_path_segment(bad_id, "portfolio_id")

    @pytest.mark.parametrize(
        "good_id",
        ["P-1", "portfolio_123", "ABC", "123"],
    )
    def test_accepts_valid_portfolio_id(self, good_id: str) -> None:
        from smartbroker_plus_api._resources._validation import validate_path_segment

        assert validate_path_segment(good_id, "portfolio_id") == good_id


# ---------------------------------------------------------------------------
# Fixtures for list / get tests
# ---------------------------------------------------------------------------


def _orders_response_json() -> dict[str, object]:
    return {
        "items": [_order_response_json()],
        "size": 1,
        "total": 1,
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


@pytest.mark.asyncio
class TestGetOrder:
    """get_order calls correct path and returns Orders model."""

    def test_calls_correct_path(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "GET",
            "/v1/portfolios/P-1/orders/ORD-001",
            headers=_default_headers(),
            json=None,
            params=None,
        ).thenReturn(_make_response(_orders_response_json()))

        _sync_resource(raw).get_order("P-1", "ORD-001")

        verify(raw).request(
            "GET",
            "/v1/portfolios/P-1/orders/ORD-001",
            headers=_default_headers(),
            json=None,
            params=None,
        )

    def test_returns_orders_model(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(...).thenReturn(_make_response(_orders_response_json()))

        result = _sync_resource(raw).get_order("P-1", "ORD-001")

        assert isinstance(result, Orders)
        assert len(result.items) == 1
        assert result.items[0].number == "ORD-001"

    def test_validates_order_number(self) -> None:
        raw = mock(httpx.Client)
        with pytest.raises(ValueError, match="invalid characters"):
            _sync_resource(raw).get_order("P-1", "../evil")

    async def test_calls_correct_path_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(
            "GET",
            "/v1/portfolios/P-1/orders/ORD-001",
            headers=_default_headers(),
            json=None,
            params=None,
        ).thenReturn(async_future(_make_response(_orders_response_json())))

        result = await _async_resource(raw).get_order("P-1", "ORD-001")

        assert isinstance(result, Orders)
        assert result.items[0].number == "ORD-001"


# ---------------------------------------------------------------------------
# Shared table for list endpoint parametrization
# ---------------------------------------------------------------------------

_LIST_SEGMENTS = (
    pytest.param("open", "get_open_orders", id="open"),
    pytest.param("executed", "get_executed_orders", id="executed"),
    pytest.param("all", "get_open_and_executed_orders", id="all"),
)


@pytest.mark.asyncio
class TestListOrdersRouting:
    """list endpoints: path routing across all segments."""

    @pytest.mark.parametrize(("segment", "method_name"), _LIST_SEGMENTS)
    def test_v1_path(self, segment: str, method_name: str) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "GET",
            f"/v1/portfolios/P-1/orders/{segment}",
            headers=_default_headers(),
            json=None,
            params={"orderDirection": "ALL"},
        ).thenReturn(_make_response(_orders_response_json()))

        method = getattr(_sync_resource(raw), method_name)
        result = method(
            "P-1",
            filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
        )

        assert isinstance(result, Orders)

    @pytest.mark.parametrize(("segment", "method_name"), _LIST_SEGMENTS)
    async def test_v1_path_async(self, segment: str, method_name: str) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(
            "GET",
            f"/v1/portfolios/P-1/orders/{segment}",
            headers=_default_headers(),
            json=None,
            params={"orderDirection": "ALL"},
        ).thenReturn(async_future(_make_response(_orders_response_json())))

        method = getattr(_async_resource(raw), method_name)
        result = await method(
            "P-1",
            filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
        )

        assert isinstance(result, Orders)


class TestGetOpenOrdersSync:
    """Sync get_open_orders: detailed query params and model tests."""

    def test_all_query_params_passed(self) -> None:
        raw = mock(httpx.Client)
        expected_params = {
            "orderDirection": "SELL",
            "orderStates": ["OPEN", "EXECUTED"],
            "number": "ORD-001",
            "isin": "US67066G1040",
            "exchange": "NAD",
            "from": "2026-01-01",
            "to": "2026-03-31",
            "pageOffset": "0",
            "pageSize": "20",
            "sortDirection": "DESC",
            "sortColumns": ["creationDateTime", "number"],
        }
        when(raw).request(
            "GET",
            "/v1/portfolios/P-1/orders/open",
            headers=_default_headers(),
            json=None,
            params=expected_params,
        ).thenReturn(_make_response(_orders_response_json()))

        _sync_resource(raw).get_open_orders(
            "P-1",
            filters=OrderListFilters(
                order_direction=OrderDirectionFilter.SELL,
                order_states=[OrderState.OPEN, OrderState.EXECUTED],
                number="ORD-001",
                isin="US67066G1040",
                exchange="NAD",
                from_date=date(2026, 1, 1),
                to_date=date(2026, 3, 31),
                page_offset=0,
                page_size=20,
                sort_direction=SortDirection.DESC,
                sort_columns=["creationDateTime", "number"],
            ),
        )

        verify(raw).request(
            "GET",
            "/v1/portfolios/P-1/orders/open",
            headers=_default_headers(),
            json=None,
            params=expected_params,
        )

    def test_none_optional_params_omitted(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "GET",
            "/v1/portfolios/P-1/orders/open",
            headers=_default_headers(),
            json=None,
            params={"orderDirection": "ALL"},
        ).thenReturn(_make_response(_orders_response_json()))

        _sync_resource(raw).get_open_orders(
            "P-1",
            filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
        )

        verify(raw).request(
            "GET",
            "/v1/portfolios/P-1/orders/open",
            headers=_default_headers(),
            json=None,
            params={"orderDirection": "ALL"},
        )


@pytest.mark.asyncio
class TestGetOpenOrdersAsync:
    """Async get_open_orders: detailed query params tests."""

    async def test_all_query_params(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        expected_params = {
            "orderDirection": "SELL",
            "orderStates": ["OPEN"],
            "number": "ORD-001",
            "isin": "US67066G1040",
            "exchange": "NAD",
            "from": "2026-01-01",
            "to": "2026-03-31",
            "pageOffset": "0",
            "pageSize": "10",
            "sortDirection": "ASC",
            "sortColumns": ["number"],
        }
        when(raw).request(
            "GET",
            "/v1/portfolios/P-1/orders/open",
            headers=_default_headers(),
            json=None,
            params=expected_params,
        ).thenReturn(async_future(_make_response(_orders_response_json())))

        await _async_resource(raw).get_open_orders(
            "P-1",
            filters=OrderListFilters(
                order_direction=OrderDirectionFilter.SELL,
                order_states=[OrderState.OPEN],
                number="ORD-001",
                isin="US67066G1040",
                exchange="NAD",
                from_date=date(2026, 1, 1),
                to_date=date(2026, 3, 31),
                page_offset=0,
                page_size=10,
                sort_direction=SortDirection.ASC,
                sort_columns=["number"],
            ),
        )

        verify(raw).request(
            "GET",
            "/v1/portfolios/P-1/orders/open",
            headers=_default_headers(),
            json=None,
            params=expected_params,
        )


# ---------------------------------------------------------------------------
# Account-scoped endpoints — shared parametrization
# ---------------------------------------------------------------------------

_ACCOUNT_LIST_SEGMENTS = (
    pytest.param("open", "get_open_orders_for_account", id="open"),
    pytest.param("executed", "get_executed_orders_for_account", id="executed"),
    pytest.param("all", "get_open_and_executed_orders_for_account", id="all"),
)

_ACCOUNT = "ACC-99"


@pytest.mark.asyncio
class TestGetOrderForAccount:
    """get_order_for_account calls account-scoped path."""

    def test_calls_account_scoped_path(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "GET",
            "/v1/portfolios/P-1/account/ACC-99/orders/ORD-001",
            headers=_default_headers(),
            json=None,
            params=None,
        ).thenReturn(_make_response(_orders_response_json()))

        result = _sync_resource(raw).get_order_for_account("P-1", "ORD-001", _ACCOUNT)

        assert isinstance(result, Orders)
        verify(raw).request(
            "GET",
            "/v1/portfolios/P-1/account/ACC-99/orders/ORD-001",
            headers=_default_headers(),
            json=None,
            params=None,
        )

    def test_validates_account_id(self) -> None:
        raw = mock(httpx.Client)
        with pytest.raises(ValueError, match="invalid characters"):
            _sync_resource(raw).get_order_for_account("P-1", "ORD-001", "../evil")

    async def test_calls_account_scoped_path_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(
            "GET",
            "/v1/portfolios/P-1/account/ACC-99/orders/ORD-001",
            headers=_default_headers(),
            json=None,
            params=None,
        ).thenReturn(async_future(_make_response(_orders_response_json())))

        result = await _async_resource(raw).get_order_for_account(
            "P-1", "ORD-001", _ACCOUNT
        )

        assert isinstance(result, Orders)
        verify(raw).request(
            "GET",
            "/v1/portfolios/P-1/account/ACC-99/orders/ORD-001",
            headers=_default_headers(),
            json=None,
            params=None,
        )

    async def test_validates_account_id_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        with pytest.raises(ValueError, match="invalid characters"):
            await _async_resource(raw).get_order_for_account(
                "P-1", "ORD-001", "../evil"
            )


@pytest.mark.asyncio
class TestListOrdersForAccount:
    """Account-scoped list endpoints use V1 path with account segment."""

    @pytest.mark.parametrize(("segment", "method_name"), _ACCOUNT_LIST_SEGMENTS)
    def test_uses_v1_account_path(self, segment: str, method_name: str) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "GET",
            f"/v1/portfolios/P-1/account/ACC-99/orders/{segment}",
            headers=_default_headers(),
            json=None,
            params={"orderDirection": "ALL"},
        ).thenReturn(_make_response(_orders_response_json()))

        method = getattr(_sync_resource(raw), method_name)
        result = method(
            "P-1",
            _ACCOUNT,
            filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
        )

        assert isinstance(result, Orders)
        verify(raw).request(
            "GET",
            f"/v1/portfolios/P-1/account/ACC-99/orders/{segment}",
            headers=_default_headers(),
            json=None,
            params={"orderDirection": "ALL"},
        )

    @pytest.mark.parametrize(("segment", "method_name"), _ACCOUNT_LIST_SEGMENTS)
    def test_validates_account_id(self, segment: str, method_name: str) -> None:
        raw = mock(httpx.Client)
        method = getattr(_sync_resource(raw), method_name)
        with pytest.raises(ValueError, match="invalid characters"):
            method(
                "P-1",
                "../evil",
                filters=OrderListFilters(
                    order_direction=OrderDirectionFilter.ALL,
                ),
            )

    def test_forwards_all_query_params(self) -> None:
        raw = mock(httpx.Client)
        expected_params = {
            "orderDirection": "SELL",
            "orderStates": ["OPEN"],
            "number": "ORD-001",
            "isin": "US67066G1040",
            "exchange": "NAD",
            "from": "2026-01-01",
            "to": "2026-03-31",
            "pageOffset": "0",
            "pageSize": "20",
            "sortDirection": "DESC",
            "sortColumns": ["creationDateTime"],
        }
        when(raw).request(
            "GET",
            "/v1/portfolios/P-1/account/ACC-99/orders/open",
            headers=_default_headers(),
            json=None,
            params=expected_params,
        ).thenReturn(_make_response(_orders_response_json()))

        _sync_resource(raw).get_open_orders_for_account(
            "P-1",
            _ACCOUNT,
            filters=OrderListFilters(
                order_direction=OrderDirectionFilter.SELL,
                order_states=[OrderState.OPEN],
                number="ORD-001",
                isin="US67066G1040",
                exchange="NAD",
                from_date=date(2026, 1, 1),
                to_date=date(2026, 3, 31),
                page_offset=0,
                page_size=20,
                sort_direction=SortDirection.DESC,
                sort_columns=["creationDateTime"],
            ),
        )

        verify(raw).request(
            "GET",
            "/v1/portfolios/P-1/account/ACC-99/orders/open",
            headers=_default_headers(),
            json=None,
            params=expected_params,
        )

    @pytest.mark.parametrize(("segment", "method_name"), _ACCOUNT_LIST_SEGMENTS)
    async def test_uses_v1_account_path_async(
        self, segment: str, method_name: str
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(
            "GET",
            f"/v1/portfolios/P-1/account/ACC-99/orders/{segment}",
            headers=_default_headers(),
            json=None,
            params={"orderDirection": "ALL"},
        ).thenReturn(async_future(_make_response(_orders_response_json())))

        method = getattr(_async_resource(raw), method_name)
        result = await method(
            "P-1",
            _ACCOUNT,
            filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
        )

        assert isinstance(result, Orders)
        verify(raw).request(
            "GET",
            f"/v1/portfolios/P-1/account/ACC-99/orders/{segment}",
            headers=_default_headers(),
            json=None,
            params={"orderDirection": "ALL"},
        )

    @pytest.mark.parametrize(("segment", "method_name"), _ACCOUNT_LIST_SEGMENTS)
    async def test_validates_account_id_async(
        self, segment: str, method_name: str
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        method = getattr(_async_resource(raw), method_name)
        with pytest.raises(ValueError, match="invalid characters"):
            await method(
                "P-1",
                "../evil",
                filters=OrderListFilters(
                    order_direction=OrderDirectionFilter.ALL,
                ),
            )

    async def test_forwards_all_query_params_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        expected_params = {
            "orderDirection": "SELL",
            "orderStates": ["OPEN"],
            "number": "ORD-001",
            "isin": "US67066G1040",
            "exchange": "NAD",
            "from": "2026-01-01",
            "to": "2026-03-31",
            "pageOffset": "0",
            "pageSize": "20",
            "sortDirection": "DESC",
            "sortColumns": ["creationDateTime"],
        }
        when(raw).request(
            "GET",
            "/v1/portfolios/P-1/account/ACC-99/orders/open",
            headers=_default_headers(),
            json=None,
            params=expected_params,
        ).thenReturn(async_future(_make_response(_orders_response_json())))

        await _async_resource(raw).get_open_orders_for_account(
            "P-1",
            _ACCOUNT,
            filters=OrderListFilters(
                order_direction=OrderDirectionFilter.SELL,
                order_states=[OrderState.OPEN],
                number="ORD-001",
                isin="US67066G1040",
                exchange="NAD",
                from_date=date(2026, 1, 1),
                to_date=date(2026, 3, 31),
                page_offset=0,
                page_size=20,
                sort_direction=SortDirection.DESC,
                sort_columns=["creationDateTime"],
            ),
        )

        verify(raw).request(
            "GET",
            "/v1/portfolios/P-1/account/ACC-99/orders/open",
            headers=_default_headers(),
            json=None,
            params=expected_params,
        )


# ---------------------------------------------------------------------------
# Contract tests — method signature boundaries
# ---------------------------------------------------------------------------

_PORTFOLIO_METHODS = (
    pytest.param("get_order", id="get_order"),
    pytest.param("get_open_orders", id="get_open_orders"),
    pytest.param("get_executed_orders", id="get_executed_orders"),
    pytest.param("get_open_and_executed_orders", id="get_open_and_executed_orders"),
)

_ACCOUNT_METHODS = (
    pytest.param("get_order_for_account", id="get_order_for_account"),
    pytest.param("get_open_orders_for_account", id="get_open_orders_for_account"),
    pytest.param(
        "get_executed_orders_for_account", id="get_executed_orders_for_account"
    ),
    pytest.param(
        "get_open_and_executed_orders_for_account",
        id="get_open_and_executed_orders_for_account",
    ),
)


class TestMethodSignatureContracts:
    """Portfolio methods must not accept account_id or api_version; account methods must not accept api_version."""

    @pytest.mark.parametrize("forbidden", ["account_id", "api_version"])
    @pytest.mark.parametrize("method_name", _PORTFOLIO_METHODS)
    @pytest.mark.parametrize(
        "resource_cls", [OrdersResource, AsyncOrders], ids=["sync", "async"]
    )
    def test_portfolio_method_rejects_forbidden(
        self, method_name: str, resource_cls: type, forbidden: str
    ) -> None:
        sig = inspect.signature(getattr(resource_cls, method_name))
        assert forbidden not in sig.parameters

    @pytest.mark.parametrize("method_name", _ACCOUNT_METHODS)
    @pytest.mark.parametrize(
        "resource_cls", [OrdersResource, AsyncOrders], ids=["sync", "async"]
    )
    def test_account_method_rejects_api_version(
        self, method_name: str, resource_cls: type
    ) -> None:
        sig = inspect.signature(getattr(resource_cls, method_name))
        assert "api_version" not in sig.parameters

    @pytest.mark.parametrize(
        "resource_cls", [OrdersResource, AsyncOrders], ids=["sync", "async"]
    )
    def test_constructor_rejects_api_version(self, resource_cls: type) -> None:
        sig = inspect.signature(resource_cls)
        assert "api_version" not in sig.parameters


# ---------------------------------------------------------------------------
# _mask_id
# ---------------------------------------------------------------------------


class TestMaskId:
    """Account identifier masking for debug logs."""

    @pytest.mark.parametrize(
        ("raw", "expected"),
        [
            ("ACC-99", "***C-99"),
            ("ABCDE", "***BCDE"),
            ("AB", "***"),
            ("", "***"),
            ("ABCD", "***"),
            ("ABCDEFGHIJ", "***GHIJ"),
        ],
    )
    def test_masks_account_id(self, raw: str, expected: str) -> None:
        assert _mask_id(raw) == expected


class TestOrderListFiltersValidation:
    """OrderListFilters rejects invalid pagination values at construction."""

    @pytest.mark.parametrize(
        "page_offset,page_size,match",
        [
            (-1, None, "page_offset"),
            (None, 0, "page_size"),
        ],
    )
    def test_invalid_pagination_raises(
        self,
        page_offset: int | None,
        page_size: int | None,
        match: str,
    ) -> None:
        with pytest.raises(ValueError, match=match):
            OrderListFilters(
                order_direction=OrderDirectionFilter.ALL,
                page_offset=page_offset,
                page_size=page_size,
            )

    def test_valid_pagination(self) -> None:
        f = OrderListFilters(
            order_direction=OrderDirectionFilter.ALL, page_offset=0, page_size=1
        )
        assert f.page_offset == 0
        assert f.page_size == 1
        f2 = OrderListFilters(order_direction=OrderDirectionFilter.ALL)
        assert f2.page_offset is None
        assert f2.page_size is None


from smartbroker_plus_api import OrderStateScope  # noqa: E402


@pytest.mark.asyncio
class TestOrdersGetFacade:
    """Orders.get dispatches to portfolio- and account-scoped paths."""

    def test_get_portfolio_scope(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "GET",
            "/v1/portfolios/P-1/orders/ORD-001",
            headers=_default_headers(),
            json=None,
            params=None,
        ).thenReturn(_make_response(_orders_response_json()))

        result = _sync_resource(raw).get("P-1", "ORD-001")

        assert isinstance(result, Orders)
        verify(raw).request(
            "GET",
            "/v1/portfolios/P-1/orders/ORD-001",
            headers=_default_headers(),
            json=None,
            params=None,
        )

    def test_get_account_scope(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "GET",
            "/v1/portfolios/P-1/account/ACC-9/orders/ORD-001",
            headers=_default_headers(),
            json=None,
            params=None,
        ).thenReturn(_make_response(_orders_response_json()))

        _sync_resource(raw).get("P-1", "ORD-001", account_id="ACC-9")

        verify(raw).request(
            "GET",
            "/v1/portfolios/P-1/account/ACC-9/orders/ORD-001",
            headers=_default_headers(),
            json=None,
            params=None,
        )

    def test_get_validates_order_number(self) -> None:
        raw = mock(httpx.Client)
        with pytest.raises(ValueError, match="invalid characters"):
            _sync_resource(raw).get("P-1", "../evil")

    async def test_get_portfolio_scope_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(
            "GET",
            "/v1/portfolios/P-1/orders/ORD-001",
            headers=_default_headers(),
            json=None,
            params=None,
        ).thenReturn(async_future(_make_response(_orders_response_json())))

        result = await _async_resource(raw).get("P-1", "ORD-001")
        assert isinstance(result, Orders)

    async def test_get_account_scope_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(
            "GET",
            "/v1/portfolios/P-1/account/ACC-9/orders/ORD-001",
            headers=_default_headers(),
            json=None,
            params=None,
        ).thenReturn(async_future(_make_response(_orders_response_json())))

        await _async_resource(raw).get("P-1", "ORD-001", account_id="ACC-9")


@pytest.mark.asyncio
class TestOrdersListFacade:
    """Orders.list dispatches to v1 and v2 endpoints based on parameters."""

    def test_list_v1_portfolio_scope(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "GET",
            "/v1/portfolios/P-1/orders/open",
            headers=_default_headers(),
            json=None,
            params={"orderDirection": "ALL"},
        ).thenReturn(_make_response(_orders_response_json()))

        result = _sync_resource(raw).list(
            "P-1",
            scope=OrderStateScope.OPEN,
            filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
        )

        assert isinstance(result, Orders)
        verify(raw).request(
            "GET",
            "/v1/portfolios/P-1/orders/open",
            headers=_default_headers(),
            json=None,
            params={"orderDirection": "ALL"},
        )

    def test_list_v2_when_include_partial_executions(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "GET",
            "/v2/portfolios/P-1/orders/all",
            headers=_default_headers(),
            json=None,
            params={"orderDirection": "ALL"},
        ).thenReturn(_make_response(_orders_response_json()))

        _sync_resource(raw).list(
            "P-1",
            scope=OrderStateScope.ALL,
            filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
            include_partial_executions=True,
        )

        verify(raw).request(
            "GET",
            "/v2/portfolios/P-1/orders/all",
            headers=_default_headers(),
            json=None,
            params={"orderDirection": "ALL"},
        )

    def test_list_v1_account_scope(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "GET",
            "/v1/portfolios/P-1/account/ACC-9/orders/executed",
            headers=_default_headers(),
            json=None,
            params={"orderDirection": "ALL"},
        ).thenReturn(_make_response(_orders_response_json()))

        _sync_resource(raw).list(
            "P-1",
            scope=OrderStateScope.EXECUTED,
            filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
            account_id="ACC-9",
        )

        verify(raw).request(
            "GET",
            "/v1/portfolios/P-1/account/ACC-9/orders/executed",
            headers=_default_headers(),
            json=None,
            params={"orderDirection": "ALL"},
        )

    def test_list_rejects_partial_executions_with_account(self) -> None:
        raw = mock(httpx.Client)
        with pytest.raises(ValueError, match="not supported with account_id"):
            _sync_resource(raw).list(
                "P-1",
                scope=OrderStateScope.OPEN,
                filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
                account_id="ACC-9",
                include_partial_executions=True,
            )

    async def test_list_v1_portfolio_scope_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(
            "GET",
            "/v1/portfolios/P-1/orders/open",
            headers=_default_headers(),
            json=None,
            params={"orderDirection": "ALL"},
        ).thenReturn(async_future(_make_response(_orders_response_json())))

        result = await _async_resource(raw).list(
            "P-1",
            scope=OrderStateScope.OPEN,
            filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
        )

        assert isinstance(result, Orders)

    async def test_list_v2_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(
            "GET",
            "/v2/portfolios/P-1/orders/all",
            headers=_default_headers(),
            json=None,
            params={"orderDirection": "ALL"},
        ).thenReturn(async_future(_make_response(_orders_response_json())))

        await _async_resource(raw).list(
            "P-1",
            scope=OrderStateScope.ALL,
            filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
            include_partial_executions=True,
        )


@pytest.mark.asyncio
class TestOrdersCalculateFacade:
    """Orders.calculate and Orders.calculate_realtime dispatch via helpers."""

    def test_calculate_calls_basic_path_with_serialized_body(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "POST",
            "/v1/portfolios/P-1/orders/calculate/basic",
            headers=_default_headers(),
            json=_order_request_payload(),
            params=None,
        ).thenReturn(_make_response(_calculation_response_json()))

        result = _sync_resource(raw).calculate("P-1", _basic_order_request())

        assert isinstance(result, CalculationResponse)
        verify(raw).request(
            "POST",
            "/v1/portfolios/P-1/orders/calculate/basic",
            headers=_default_headers(),
            json=_order_request_payload(),
            params=None,
        )

    def test_calculate_realtime_calls_realtime_path(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "POST",
            "/v1/portfolios/P-1/orders/calculate/realtime",
            headers=_default_headers(),
            json=_realtime_request_payload(),
            params=None,
        ).thenReturn(_make_response(_calculation_realtime_response_json()))

        result = _sync_resource(raw).calculate_realtime(
            "P-1", _realtime_order_request()
        )
        assert isinstance(result, CalculationRealtimeResponse)

    async def test_calculate_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(
            "POST",
            "/v1/portfolios/P-1/orders/calculate/basic",
            headers=_default_headers(),
            json=_order_request_payload(),
            params=None,
        ).thenReturn(async_future(_make_response(_calculation_response_json())))

        result = await _async_resource(raw).calculate("P-1", _basic_order_request())
        assert isinstance(result, CalculationResponse)

    async def test_calculate_realtime_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(
            "POST",
            "/v1/portfolios/P-1/orders/calculate/realtime",
            headers=_default_headers(),
            json=_realtime_request_payload(),
            params=None,
        ).thenReturn(
            async_future(_make_response(_calculation_realtime_response_json()))
        )

        result = await _async_resource(raw).calculate_realtime(
            "P-1", _realtime_order_request()
        )
        assert isinstance(result, CalculationRealtimeResponse)


@pytest.mark.asyncio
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

    async def test_place_dispatches_via_guard_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        guard = mock(AsyncTwoFactorGuardedHttpTransport)
        expected = Order.model_validate(_order_response_json())
        when(guard).request(...).thenReturn(async_future(expected))

        resource = _async_create_resource(raw, guard)
        result = await resource.place(_PORTFOLIO, _calculated_order())
        assert isinstance(result, Order)
        verify(guard).request(
            "POST",
            _CREATE_PATH,
            response_model=Order,
            json_body=_calculated_order_body(),
        )

    async def test_place_realtime_async_includes_customer_id(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        guard = mock(AsyncTwoFactorGuardedHttpTransport)
        when(guard).request(...).thenReturn(
            async_future(Order.model_validate(_order_response_json()))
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


@pytest.mark.asyncio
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

    async def test_cancel_dispatches_via_guard_async(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        guard = mock(AsyncTwoFactorGuardedHttpTransport)
        when(guard).request_void(...).thenReturn(async_future(None))

        resource = _async_create_resource(raw, guard)
        await resource.cancel(_PORTFOLIO, _ORDER_NUMBER)

        verify(guard).request_void("DELETE", _CANCEL_PATH)
