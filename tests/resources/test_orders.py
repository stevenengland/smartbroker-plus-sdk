"""Tests for the Orders resource."""

import inspect
from datetime import date
from collections.abc import Awaitable, Callable
from typing import Optional, cast

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_api.auth.two_factor import AsyncTwoFactorClient, TwoFactorClient
from smartbroker_plus_api.exceptions import (
    BuyingPowerExceededError,
    InsufficientBalanceError,
    NotFoundError,
    OrderRejectedError,
    TwoFactorError,
)
from smartbroker_plus_api.models.common import (
    ApiVersion,
    OrderDirection,
    OrderDirectionFilter,
    OrderModel,
    OrderState,
    SortDirection,
)
from smartbroker_plus_api.models.orders import (
    CalculatedOrder,
    CalculatedRealtimeOrder,
    CalculationRealtimeResponse,
    CalculationResponse,
    Order,
    OrderRequest,
    Orders,
    RealtimeOrderRequest,
)
from smartbroker_plus_api.resources.orders import (
    AsyncOrders,
    OrderListFilters,
    Orders as OrdersResource,
    _mask_id,
)
from smartbroker_plus_api.transport.http_client import AsyncHttpClient, HttpClient
from tests.transport.conftest import async_future

_API_KEY = "key"
_BEARER = "tok"
_TWO_FA_TOKEN_ID = "2fa-token-id"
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


def _make_void_response(status_code: int = 200) -> httpx.Response:
    return httpx.Response(
        status_code,
        request=httpx.Request("DELETE", "http://test/"),
    )


def _make_not_found_response() -> httpx.Response:
    return httpx.Response(
        404,
        json={"status": 404, "title": "Not found"},
        request=httpx.Request("DELETE", "http://test/"),
    )


def _make_error_response(message_key: str) -> httpx.Response:
    return httpx.Response(
        400,
        json={
            "type": "about:blank",
            "title": "Invalid request",
            "status": 400,
            "detail": message_key,
            "properties": {"messageKey": message_key},
        },
        request=httpx.Request("POST", "http://test/"),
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


def _create_headers(two_fa_token: str = _TWO_FA_TOKEN_ID) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {_BEARER}",
        "X-API-KEY": _API_KEY,
        "X-2FA-TOKEN": two_fa_token,
    }


def _sync_create_resource(
    raw: httpx.Client,
    two_fa: TwoFactorClient,
) -> OrdersResource:
    return OrdersResource(
        HttpClient(client=raw, api_key=_API_KEY, bearer_token=_BEARER),
        two_factor=two_fa,
        bearer_token_source=lambda: _BEARER,
    )


def _async_create_resource(
    raw: httpx.AsyncClient,
    two_fa: AsyncTwoFactorClient,
    bearer_token_source=None,  # noqa: WPS110
) -> AsyncOrders:
    return AsyncOrders(
        AsyncHttpClient(client=raw, api_key=_API_KEY, bearer_token=_BEARER),
        two_factor=two_fa,
        bearer_token_source=bearer_token_source or (lambda: _BEARER),
    )


# ---------------------------------------------------------------------------
# Sync
# ---------------------------------------------------------------------------


class TestOrdersSync:
    """Sync Orders resource calls transport with correct paths and bodies."""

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
            HttpClient(client=raw, api_key="key", bearer_token="tok")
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
        http = HttpClient(client=raw, api_key="key", bearer_token="tok")

        result = OrdersResource(http).calculate_order("P-1", _basic_order_request())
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
            HttpClient(client=raw, api_key="key", bearer_token="tok")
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
        http = HttpClient(client=raw, api_key="key", bearer_token="tok")

        result = OrdersResource(http).calculate_realtime_order(
            "P-1",
            _realtime_order_request(),
        )
        assert isinstance(result, CalculationRealtimeResponse)
        assert result.order_data.isin == "US67066G1040"


# ---------------------------------------------------------------------------
# Sync — create_basic_order
# ---------------------------------------------------------------------------


class TestCreateBasicOrderSync:
    """Sync create_basic_order acquires 2FA token and submits order."""

    def test_creates_order_with_2fa_token_header(self) -> None:
        raw = mock(httpx.Client)
        two_fa = mock(TwoFactorClient)
        when(two_fa).acquire_approved_token(_BEARER).thenReturn(_TWO_FA_TOKEN_ID)
        when(raw).request(
            "POST",
            _CREATE_PATH,
            headers=_create_headers(),
            json=_calculated_order_body(),
            params=None,
        ).thenReturn(_make_response(_order_response_json()))

        resource = _sync_create_resource(raw, two_fa)
        result = resource.create_basic_order(_PORTFOLIO, _calculated_order())

        assert isinstance(result, Order)
        assert result.id == 12345
        assert result.isin == "US67066G1040"


class TestCreateRealtimeOrderSync:
    """Sync create_realtime_order acquires 2FA token and submits order."""

    def test_creates_order_with_2fa_token_header(self) -> None:
        raw = mock(httpx.Client)
        two_fa = mock(TwoFactorClient)
        when(two_fa).acquire_approved_token(_BEARER).thenReturn(_TWO_FA_TOKEN_ID)
        when(raw).request(
            "POST",
            _CREATE_REALTIME_PATH,
            headers=_create_headers(),
            json=_calculated_realtime_order_body(),
            params=None,
        ).thenReturn(_make_response(_order_response_json()))

        resource = _sync_create_resource(raw, two_fa)
        result = resource.create_realtime_order(
            _PORTFOLIO, _calculated_realtime_order()
        )

        assert isinstance(result, Order)
        assert result.id == 12345
        assert result.isin == "US67066G1040"

    def test_includes_customer_id_when_provided(self) -> None:
        raw = mock(httpx.Client)
        two_fa = mock(TwoFactorClient)
        when(two_fa).acquire_approved_token(_BEARER).thenReturn(_TWO_FA_TOKEN_ID)
        when(raw).request(
            "POST",
            _CREATE_REALTIME_PATH,
            headers=_create_headers(),
            json=_calculated_realtime_order_body(customer_id="CUST-1"),
            params=None,
        ).thenReturn(_make_response(_order_response_json()))

        resource = _sync_create_resource(raw, two_fa)
        result = resource.create_realtime_order(
            _PORTFOLIO, _calculated_realtime_order(), customer_id="CUST-1"
        )

        assert isinstance(result, Order)
        verify(raw).request(
            "POST",
            _CREATE_REALTIME_PATH,
            headers=_create_headers(),
            json=_calculated_realtime_order_body(customer_id="CUST-1"),
            params=None,
        )


# ---------------------------------------------------------------------------
# Sync — shared create-order error scenarios (basic + realtime)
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
    def test_2fa_failure_propagates(
        self, path: str, body_fn: Callable[[], object], call: Callable[..., object]
    ) -> None:
        raw = mock(httpx.Client)
        two_fa = mock(TwoFactorClient)
        when(two_fa).acquire_approved_token(_BEARER).thenRaise(
            TwoFactorError("2FA approval timed out")
        )

        resource = _sync_create_resource(raw, two_fa)
        with pytest.raises(TwoFactorError, match="timed out"):
            call(resource)

    @pytest.mark.parametrize(("path", "body_fn", "call"), _SYNC_CREATE_VARIANTS)
    @pytest.mark.parametrize(
        ("message_key", "expected_exception"),
        [
            ("ORDER_REJECTED", OrderRejectedError),
            ("INSUFFICIENT_BALANCE", InsufficientBalanceError),
            ("BUYINGPOWER_EXCEEDED", BuyingPowerExceededError),
        ],
    )
    def test_vendor_rejection_raises_domain_exception(
        self,
        path: str,
        body_fn: Callable[[], object],
        call: Callable[..., object],
        message_key: str,
        expected_exception: type,
    ) -> None:
        raw = mock(httpx.Client)
        two_fa = mock(TwoFactorClient)
        when(two_fa).acquire_approved_token(_BEARER).thenReturn(_TWO_FA_TOKEN_ID)
        when(raw).request(
            "POST",
            path,
            headers=_create_headers(),
            json=body_fn(),
            params=None,
        ).thenReturn(_make_error_response(message_key))

        resource = _sync_create_resource(raw, two_fa)
        with pytest.raises(expected_exception):
            call(resource)

    @pytest.mark.parametrize(("path", "body_fn", "call"), _SYNC_CREATE_VARIANTS)
    @pytest.mark.parametrize(
        "kwargs",
        [
            pytest.param(
                {"bearer_token_source": lambda: _BEARER}, id="missing-two-factor"
            ),
            pytest.param(
                {"two_factor": mock(TwoFactorClient)}, id="missing-bearer-source"
            ),
        ],
    )
    def test_raises_when_2fa_config_incomplete(
        self,
        path: str,
        body_fn: Callable[[], object],
        call: Callable[..., object],
        kwargs: dict[str, object],
    ) -> None:
        resource = OrdersResource(
            HttpClient(
                client=mock(httpx.Client), api_key=_API_KEY, bearer_token=_BEARER
            ),
            **kwargs,
        )
        with pytest.raises(RuntimeError, match="2FA client and bearer token source"):
            call(resource)


# ---------------------------------------------------------------------------
# Sync — cancel_order
# ---------------------------------------------------------------------------


class TestCancelOrderSync:
    """Sync cancel_order acquires 2FA token and sends DELETE."""

    def test_cancels_order_with_2fa_token_header(self) -> None:
        raw = mock(httpx.Client)
        two_fa = mock(TwoFactorClient)
        when(two_fa).acquire_approved_token(_BEARER).thenReturn(_TWO_FA_TOKEN_ID)
        when(raw).request(
            "DELETE",
            _CANCEL_PATH,
            headers=_create_headers(),
            json=None,
            params=None,
        ).thenReturn(_make_void_response())

        resource = _sync_create_resource(raw, two_fa)
        result = resource.cancel_order(_PORTFOLIO, _ORDER_NUMBER)

        assert result is None
        verify(raw).request(
            "DELETE",
            _CANCEL_PATH,
            headers=_create_headers(),
            json=None,
            params=None,
        )

    def test_2fa_failure_propagates(self) -> None:
        raw = mock(httpx.Client)
        two_fa = mock(TwoFactorClient)
        when(two_fa).acquire_approved_token(_BEARER).thenRaise(
            TwoFactorError("2FA approval timed out")
        )

        resource = _sync_create_resource(raw, two_fa)
        with pytest.raises(TwoFactorError, match="timed out"):
            resource.cancel_order(_PORTFOLIO, _ORDER_NUMBER)

    def test_not_found_raises(self) -> None:
        raw = mock(httpx.Client)
        two_fa = mock(TwoFactorClient)
        when(two_fa).acquire_approved_token(_BEARER).thenReturn(_TWO_FA_TOKEN_ID)
        when(raw).request(
            "DELETE",
            _CANCEL_PATH,
            headers=_create_headers(),
            json=None,
            params=None,
        ).thenReturn(_make_not_found_response())

        resource = _sync_create_resource(raw, two_fa)
        with pytest.raises(NotFoundError):
            resource.cancel_order(_PORTFOLIO, _ORDER_NUMBER)

    @pytest.mark.parametrize(
        "kwargs",
        [
            pytest.param(
                {"bearer_token_source": lambda: _BEARER}, id="missing-two-factor"
            ),
            pytest.param(
                {"two_factor": mock(TwoFactorClient)}, id="missing-bearer-source"
            ),
        ],
    )
    def test_raises_when_2fa_config_incomplete(self, kwargs: dict[str, object]) -> None:
        resource = OrdersResource(
            HttpClient(
                client=mock(httpx.Client), api_key=_API_KEY, bearer_token=_BEARER
            ),
            **kwargs,
        )
        with pytest.raises(RuntimeError, match="2FA client and bearer token source"):
            resource.cancel_order(_PORTFOLIO, _ORDER_NUMBER)

    def test_validates_order_number(self) -> None:
        raw = mock(httpx.Client)
        two_fa = mock(TwoFactorClient)
        when(two_fa).acquire_approved_token(_BEARER).thenReturn(_TWO_FA_TOKEN_ID)

        resource = _sync_create_resource(raw, two_fa)
        with pytest.raises(ValueError, match="invalid characters"):
            resource.cancel_order(_PORTFOLIO, "../evil")


# ---------------------------------------------------------------------------
# Async — calculate
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestOrdersAsync:
    """Async Orders resource mirrors sync behavior."""

    async def test_calculate_order_calls_correct_path_and_body(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(
            "POST",
            "/v1/portfolios/P-1/orders/calculate/basic",
            headers={"Authorization": "Bearer tok", "X-API-KEY": "key"},
            json=_order_request_payload(),
            params=None,
        ).thenReturn(async_future(_make_response(_calculation_response_json())))

        resource = AsyncOrders(
            AsyncHttpClient(client=raw, api_key="key", bearer_token="tok")
        )
        await resource.calculate_order("P-1", _basic_order_request())

        verify(raw).request(
            "POST",
            "/v1/portfolios/P-1/orders/calculate/basic",
            headers={"Authorization": "Bearer tok", "X-API-KEY": "key"},
            json=_order_request_payload(),
            params=None,
        )

    async def test_calculate_order_returns_typed_model(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(
            async_future(_make_response(_calculation_response_json()))
        )
        http = AsyncHttpClient(client=raw, api_key="key", bearer_token="tok")

        result = await AsyncOrders(http).calculate_order(
            "P-1",
            _basic_order_request(),
        )
        assert isinstance(result, CalculationResponse)
        assert result.order_data.isin == "US67066G1040"

    async def test_calculate_realtime_order_calls_correct_path(self) -> None:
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
            AsyncHttpClient(client=raw, api_key="key", bearer_token="tok")
        )
        await resource.calculate_realtime_order("P-1", _realtime_order_request())

        verify(raw).request(
            "POST",
            "/v1/portfolios/P-1/orders/calculate/realtime",
            headers={"Authorization": "Bearer tok", "X-API-KEY": "key"},
            json=_realtime_request_payload(),
            params=None,
        )

    async def test_calculate_realtime_order_returns_typed_model(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(
            async_future(_make_response(_calculation_realtime_response_json()))
        )
        http = AsyncHttpClient(client=raw, api_key="key", bearer_token="tok")

        result = await AsyncOrders(http).calculate_realtime_order(
            "P-1",
            _realtime_order_request(),
        )
        assert isinstance(result, CalculationRealtimeResponse)
        assert result.order_data.isin == "US67066G1040"


# ---------------------------------------------------------------------------
# Async — create_basic_order
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestCreateBasicOrderAsync:
    """Async create_basic_order acquires 2FA token and submits order."""

    async def test_creates_order_with_2fa_token_header(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        two_fa = mock(AsyncTwoFactorClient)
        when(two_fa).acquire_approved_token(_BEARER).thenReturn(
            async_future(_TWO_FA_TOKEN_ID)
        )
        when(raw).request(
            "POST",
            _CREATE_PATH,
            headers=_create_headers(),
            json=_calculated_order_body(),
            params=None,
        ).thenReturn(async_future(_make_response(_order_response_json())))

        resource = _async_create_resource(raw, two_fa)
        result = await resource.create_basic_order(_PORTFOLIO, _calculated_order())

        assert isinstance(result, Order)
        assert result.id == 12345

    async def test_creates_order_with_awaitable_bearer_source(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        two_fa = mock(AsyncTwoFactorClient)
        when(two_fa).acquire_approved_token(_BEARER).thenReturn(
            async_future(_TWO_FA_TOKEN_ID)
        )
        when(raw).request(
            "POST",
            _CREATE_PATH,
            headers=_create_headers(),
            json=_calculated_order_body(),
            params=None,
        ).thenReturn(async_future(_make_response(_order_response_json())))

        async def _async_bearer() -> str:
            return _BEARER

        resource = _async_create_resource(
            raw, two_fa, bearer_token_source=_async_bearer
        )
        result = await resource.create_basic_order(_PORTFOLIO, _calculated_order())

        assert isinstance(result, Order)
        assert result.id == 12345


@pytest.mark.asyncio
class TestCreateRealtimeOrderAsync:
    """Async create_realtime_order acquires 2FA token and submits order."""

    async def test_creates_order_with_2fa_token_header(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        two_fa = mock(AsyncTwoFactorClient)
        when(two_fa).acquire_approved_token(_BEARER).thenReturn(
            async_future(_TWO_FA_TOKEN_ID)
        )
        when(raw).request(
            "POST",
            _CREATE_REALTIME_PATH,
            headers=_create_headers(),
            json=_calculated_realtime_order_body(),
            params=None,
        ).thenReturn(async_future(_make_response(_order_response_json())))

        resource = _async_create_resource(raw, two_fa)
        result = await resource.create_realtime_order(
            _PORTFOLIO, _calculated_realtime_order()
        )

        assert isinstance(result, Order)
        assert result.id == 12345

    async def test_includes_customer_id_when_provided(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        two_fa = mock(AsyncTwoFactorClient)
        when(two_fa).acquire_approved_token(_BEARER).thenReturn(
            async_future(_TWO_FA_TOKEN_ID)
        )
        when(raw).request(
            "POST",
            _CREATE_REALTIME_PATH,
            headers=_create_headers(),
            json=_calculated_realtime_order_body(customer_id="CUST-1"),
            params=None,
        ).thenReturn(async_future(_make_response(_order_response_json())))

        resource = _async_create_resource(raw, two_fa)
        result = await resource.create_realtime_order(
            _PORTFOLIO, _calculated_realtime_order(), customer_id="CUST-1"
        )

        assert isinstance(result, Order)
        verify(raw).request(
            "POST",
            _CREATE_REALTIME_PATH,
            headers=_create_headers(),
            json=_calculated_realtime_order_body(customer_id="CUST-1"),
            params=None,
        )

    async def test_creates_order_with_awaitable_bearer_source(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        two_fa = mock(AsyncTwoFactorClient)
        when(two_fa).acquire_approved_token(_BEARER).thenReturn(
            async_future(_TWO_FA_TOKEN_ID)
        )
        when(raw).request(
            "POST",
            _CREATE_REALTIME_PATH,
            headers=_create_headers(),
            json=_calculated_realtime_order_body(),
            params=None,
        ).thenReturn(async_future(_make_response(_order_response_json())))

        async def _async_bearer() -> str:
            return _BEARER

        resource = _async_create_resource(
            raw, two_fa, bearer_token_source=_async_bearer
        )
        result = await resource.create_realtime_order(
            _PORTFOLIO, _calculated_realtime_order()
        )

        assert isinstance(result, Order)
        assert result.id == 12345


# ---------------------------------------------------------------------------
# Async — shared create-order error scenarios (basic + realtime)
# ---------------------------------------------------------------------------

_ASYNC_CREATE_VARIANTS = (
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


@pytest.mark.asyncio
class TestCreateOrderAsyncErrors:
    """Shared error scenarios for async create_basic_order and create_realtime_order."""

    @pytest.mark.parametrize(("path", "body_fn", "call"), _ASYNC_CREATE_VARIANTS)
    async def test_2fa_failure_propagates(
        self,
        path: str,
        body_fn: Callable[[], object],
        call: Callable[..., Awaitable[object]],
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        two_fa = mock(AsyncTwoFactorClient)
        when(two_fa).acquire_approved_token(_BEARER).thenRaise(
            TwoFactorError("2FA approval timed out")
        )

        resource = _async_create_resource(raw, two_fa)
        with pytest.raises(TwoFactorError, match="timed out"):
            await call(resource)

    @pytest.mark.parametrize(("path", "body_fn", "call"), _ASYNC_CREATE_VARIANTS)
    @pytest.mark.parametrize(
        ("message_key", "expected_exception"),
        [
            ("ORDER_REJECTED", OrderRejectedError),
            ("INSUFFICIENT_BALANCE", InsufficientBalanceError),
            ("BUYINGPOWER_EXCEEDED", BuyingPowerExceededError),
        ],
    )
    async def test_vendor_rejection_raises_domain_exception(
        self,
        path: str,
        body_fn: Callable[[], object],
        call: Callable[..., Awaitable[object]],
        message_key: str,
        expected_exception: type,
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        two_fa = mock(AsyncTwoFactorClient)
        when(two_fa).acquire_approved_token(_BEARER).thenReturn(
            async_future(_TWO_FA_TOKEN_ID)
        )
        when(raw).request(
            "POST",
            path,
            headers=_create_headers(),
            json=body_fn(),
            params=None,
        ).thenReturn(async_future(_make_error_response(message_key)))

        resource = _async_create_resource(raw, two_fa)
        with pytest.raises(expected_exception):
            await call(resource)

    @pytest.mark.parametrize(("path", "body_fn", "call"), _ASYNC_CREATE_VARIANTS)
    @pytest.mark.parametrize(
        "kwargs",
        [
            pytest.param(
                {"bearer_token_source": lambda: _BEARER}, id="missing-two-factor"
            ),
            pytest.param(
                {"two_factor": mock(AsyncTwoFactorClient)}, id="missing-bearer-source"
            ),
        ],
    )
    async def test_raises_when_2fa_config_incomplete(
        self,
        path: str,
        body_fn: Callable[[], object],
        call: Callable[..., Awaitable[object]],
        kwargs: dict[str, object],
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        resource = AsyncOrders(
            AsyncHttpClient(client=raw, api_key=_API_KEY, bearer_token=_BEARER),
            **kwargs,
        )
        with pytest.raises(RuntimeError, match="2FA client and bearer token source"):
            await call(resource)


# ---------------------------------------------------------------------------
# Async — cancel_order
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestCancelOrderAsync:
    """Async cancel_order acquires 2FA token and sends DELETE."""

    async def test_cancels_order_with_2fa_token_header(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        two_fa = mock(AsyncTwoFactorClient)
        when(two_fa).acquire_approved_token(_BEARER).thenReturn(
            async_future(_TWO_FA_TOKEN_ID)
        )
        when(raw).request(
            "DELETE",
            _CANCEL_PATH,
            headers=_create_headers(),
            json=None,
            params=None,
        ).thenReturn(async_future(_make_void_response()))

        resource = _async_create_resource(raw, two_fa)
        result = await resource.cancel_order(_PORTFOLIO, _ORDER_NUMBER)

        assert result is None
        verify(raw).request(
            "DELETE",
            _CANCEL_PATH,
            headers=_create_headers(),
            json=None,
            params=None,
        )

    async def test_cancels_order_with_awaitable_bearer_source(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        two_fa = mock(AsyncTwoFactorClient)
        when(two_fa).acquire_approved_token(_BEARER).thenReturn(
            async_future(_TWO_FA_TOKEN_ID)
        )
        when(raw).request(
            "DELETE",
            _CANCEL_PATH,
            headers=_create_headers(),
            json=None,
            params=None,
        ).thenReturn(async_future(_make_void_response()))

        async def _async_bearer() -> str:
            return _BEARER

        resource = _async_create_resource(
            raw, two_fa, bearer_token_source=_async_bearer
        )
        result = await resource.cancel_order(_PORTFOLIO, _ORDER_NUMBER)

        assert result is None

    async def test_2fa_failure_propagates(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        two_fa = mock(AsyncTwoFactorClient)
        when(two_fa).acquire_approved_token(_BEARER).thenRaise(
            TwoFactorError("2FA approval timed out")
        )

        resource = _async_create_resource(raw, two_fa)
        with pytest.raises(TwoFactorError, match="timed out"):
            await resource.cancel_order(_PORTFOLIO, _ORDER_NUMBER)

    async def test_not_found_raises(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        two_fa = mock(AsyncTwoFactorClient)
        when(two_fa).acquire_approved_token(_BEARER).thenReturn(
            async_future(_TWO_FA_TOKEN_ID)
        )
        when(raw).request(
            "DELETE",
            _CANCEL_PATH,
            headers=_create_headers(),
            json=None,
            params=None,
        ).thenReturn(async_future(_make_not_found_response()))

        resource = _async_create_resource(raw, two_fa)
        with pytest.raises(NotFoundError):
            await resource.cancel_order(_PORTFOLIO, _ORDER_NUMBER)

    @pytest.mark.parametrize(
        "kwargs",
        [
            pytest.param(
                {"bearer_token_source": lambda: _BEARER}, id="missing-two-factor"
            ),
            pytest.param(
                {"two_factor": mock(AsyncTwoFactorClient)}, id="missing-bearer-source"
            ),
        ],
    )
    async def test_raises_when_2fa_config_incomplete(
        self, kwargs: dict[str, object]
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        resource = AsyncOrders(
            AsyncHttpClient(client=raw, api_key=_API_KEY, bearer_token=_BEARER),
            **kwargs,
        )
        with pytest.raises(RuntimeError, match="2FA client and bearer token source"):
            await resource.cancel_order(_PORTFOLIO, _ORDER_NUMBER)

    async def test_validates_order_number(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        two_fa = mock(AsyncTwoFactorClient)
        when(two_fa).acquire_approved_token(_BEARER).thenReturn(
            async_future(_TWO_FA_TOKEN_ID)
        )

        resource = _async_create_resource(raw, two_fa)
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
        from smartbroker_plus_api.resources._validation import validate_path_segment

        with pytest.raises(ValueError, match="invalid characters"):
            validate_path_segment(bad_id, "portfolio_id")

    @pytest.mark.parametrize(
        "good_id",
        ["P-1", "portfolio_123", "ABC", "123"],
    )
    def test_accepts_valid_portfolio_id(self, good_id: str) -> None:
        from smartbroker_plus_api.resources._validation import validate_path_segment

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


def _orders_with_summaries_json() -> dict[str, object]:
    return {
        "items": [_order_response_json()],
        "partialExecutionSummaries": {"ORD-001": _order_response_json()},
        "size": 1,
        "total": 1,
    }


def _default_headers() -> dict[str, str]:
    return {"Authorization": "Bearer tok", "X-API-KEY": "key"}


def _sync_resource(
    raw: httpx.Client,
    api_version: ApiVersion = ApiVersion.V2,
) -> OrdersResource:
    return OrdersResource(
        HttpClient(client=raw, api_key="key", bearer_token="tok"),
        api_version=api_version,
    )


def _async_resource(
    raw: httpx.AsyncClient,
    api_version: ApiVersion = ApiVersion.V2,
) -> AsyncOrders:
    return AsyncOrders(
        AsyncHttpClient(client=raw, api_key="key", bearer_token="tok"),
        api_version=api_version,
    )


# ---------------------------------------------------------------------------
# Sync — get_order
# ---------------------------------------------------------------------------


class TestGetOrderSync:
    """Sync get_order calls correct path and returns Orders model."""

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


# ---------------------------------------------------------------------------
# Sync — get_open_orders
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Shared table for list endpoint parametrization
# ---------------------------------------------------------------------------

_LIST_SEGMENTS = (
    pytest.param("open", "get_open_orders", id="open"),
    pytest.param("executed", "get_executed_orders", id="executed"),
    pytest.param("all", "get_open_and_executed_orders", id="all"),
)


# ---------------------------------------------------------------------------
# Sync — list endpoints (parametrized by segment)
# ---------------------------------------------------------------------------


class TestListOrdersSyncRouting:
    """Sync list endpoints: path and version routing across all segments."""

    @pytest.mark.parametrize(("segment", "method_name"), _LIST_SEGMENTS)
    def test_v2_path(self, segment: str, method_name: str) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "GET",
            f"/v2/portfolios/P-1/orders/{segment}",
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


class TestGetOpenOrdersSync:
    """Sync get_open_orders: detailed query params, versioning, model tests."""

    def test_returns_partial_execution_summaries(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "GET",
            "/v2/portfolios/P-1/orders/open",
            headers=_default_headers(),
            json=None,
            params={"orderDirection": "ALL"},
        ).thenReturn(_make_response(_orders_with_summaries_json()))

        result = _sync_resource(raw).get_open_orders(
            "P-1",
            filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
        )

        assert isinstance(result, Orders)
        assert result.partial_execution_summaries is not None

    def test_v1_path_override(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "GET",
            "/v1/portfolios/P-1/orders/open",
            headers=_default_headers(),
            json=None,
            params={"orderDirection": "BUY"},
        ).thenReturn(_make_response(_orders_response_json()))

        _sync_resource(raw).get_open_orders(
            "P-1",
            filters=OrderListFilters(order_direction=OrderDirectionFilter.BUY),
            api_version=ApiVersion.V1,
        )

        verify(raw).request(
            "GET",
            "/v1/portfolios/P-1/orders/open",
            headers=_default_headers(),
            json=None,
            params={"orderDirection": "BUY"},
        )

    def test_resource_level_v1_default(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "GET",
            "/v1/portfolios/P-1/orders/open",
            headers=_default_headers(),
            json=None,
            params={"orderDirection": "ALL"},
        ).thenReturn(_make_response(_orders_response_json()))

        _sync_resource(raw, api_version=ApiVersion.V1).get_open_orders(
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
            "/v2/portfolios/P-1/orders/open",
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
            "/v2/portfolios/P-1/orders/open",
            headers=_default_headers(),
            json=None,
            params=expected_params,
        )

    def test_none_optional_params_omitted(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(
            "GET",
            "/v2/portfolios/P-1/orders/open",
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
            "/v2/portfolios/P-1/orders/open",
            headers=_default_headers(),
            json=None,
            params={"orderDirection": "ALL"},
        )


# ---------------------------------------------------------------------------
# Async — get_order
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestGetOrderAsync:
    """Async get_order mirrors sync behavior."""

    async def test_calls_correct_path(self) -> None:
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
# Async — list endpoints (parametrized by segment)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestListOrdersAsyncRouting:
    """Async list endpoints: path and version routing across all segments."""

    @pytest.mark.parametrize(("segment", "method_name"), _LIST_SEGMENTS)
    async def test_v2_path(self, segment: str, method_name: str) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(
            "GET",
            f"/v2/portfolios/P-1/orders/{segment}",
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
            "/v2/portfolios/P-1/orders/open",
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
            "/v2/portfolios/P-1/orders/open",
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


# ---------------------------------------------------------------------------
# Sync — account-scoped get_order_for_account
# ---------------------------------------------------------------------------


class TestGetOrderForAccountSync:
    """Sync get_order_for_account calls account-scoped path."""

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


# ---------------------------------------------------------------------------
# Sync — account-scoped list endpoints
# ---------------------------------------------------------------------------


class TestListOrdersForAccountSync:
    """Sync account-scoped list endpoints use V1 path with account segment."""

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


# ---------------------------------------------------------------------------
# Async — account-scoped get_order_for_account
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestGetOrderForAccountAsync:
    """Async get_order_for_account calls account-scoped path."""

    async def test_calls_account_scoped_path(self) -> None:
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

    async def test_validates_account_id(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        with pytest.raises(ValueError, match="invalid characters"):
            await _async_resource(raw).get_order_for_account(
                "P-1", "ORD-001", "../evil"
            )


# ---------------------------------------------------------------------------
# Async — account-scoped list endpoints
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestListOrdersForAccountAsync:
    """Async account-scoped list endpoints use V1 path with account segment."""

    @pytest.mark.parametrize(("segment", "method_name"), _ACCOUNT_LIST_SEGMENTS)
    async def test_uses_v1_account_path(self, segment: str, method_name: str) -> None:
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
    async def test_validates_account_id(self, segment: str, method_name: str) -> None:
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

    async def test_forwards_all_query_params(self) -> None:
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
    """Portfolio methods must not accept account_id; account methods must not accept api_version."""

    @pytest.mark.parametrize("method_name", _PORTFOLIO_METHODS)
    @pytest.mark.parametrize(
        "resource_cls", [OrdersResource, AsyncOrders], ids=["sync", "async"]
    )
    def test_portfolio_method_rejects_account_id(
        self, method_name: str, resource_cls: type
    ) -> None:
        sig = inspect.signature(getattr(resource_cls, method_name))
        assert "account_id" not in sig.parameters

    @pytest.mark.parametrize("method_name", _ACCOUNT_METHODS)
    @pytest.mark.parametrize(
        "resource_cls", [OrdersResource, AsyncOrders], ids=["sync", "async"]
    )
    def test_account_method_rejects_api_version(
        self, method_name: str, resource_cls: type
    ) -> None:
        sig = inspect.signature(getattr(resource_cls, method_name))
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
