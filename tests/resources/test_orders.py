"""Tests for the Orders resource."""

from typing import cast

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_api.auth.two_factor import AsyncTwoFactorClient, TwoFactorClient
from smartbroker_plus_api.exceptions import (
    BuyingPowerExceededError,
    InsufficientBalanceError,
    OrderRejectedError,
    TwoFactorError,
)
from smartbroker_plus_api.models.common import OrderDirection, OrderModel
from smartbroker_plus_api.models.orders import (
    CalculatedOrder,
    CalculationRealtimeResponse,
    CalculationResponse,
    Order,
    OrderRequest,
    RealtimeOrderRequest,
)
from smartbroker_plus_api.resources.orders import (
    AsyncOrders,
    Orders as OrdersResource,
)
from smartbroker_plus_api.transport.http_client import AsyncHttpClient, HttpClient
from tests.transport.conftest import async_future

_API_KEY = "key"
_BEARER = "tok"
_TWO_FA_TOKEN_ID = "2fa-token-id"
_PORTFOLIO = "P-1"
_CREATE_PATH = f"/v1/portfolios/{_PORTFOLIO}/orders/create/basic"


def _make_response(json_body: object) -> httpx.Response:
    return httpx.Response(
        200,
        json=json_body,
        request=httpx.Request("POST", "http://test/"),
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

    def test_2fa_failure_propagates(self) -> None:
        raw = mock(httpx.Client)
        two_fa = mock(TwoFactorClient)
        when(two_fa).acquire_approved_token(_BEARER).thenRaise(
            TwoFactorError("2FA approval timed out")
        )

        resource = _sync_create_resource(raw, two_fa)
        with pytest.raises(TwoFactorError, match="timed out"):
            resource.create_basic_order(_PORTFOLIO, _calculated_order())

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
        message_key: str,
        expected_exception: type,
    ) -> None:
        raw = mock(httpx.Client)
        two_fa = mock(TwoFactorClient)
        when(two_fa).acquire_approved_token(_BEARER).thenReturn(_TWO_FA_TOKEN_ID)
        when(raw).request(
            "POST",
            _CREATE_PATH,
            headers=_create_headers(),
            json=_calculated_order_body(),
            params=None,
        ).thenReturn(_make_error_response(message_key))

        resource = _sync_create_resource(raw, two_fa)
        with pytest.raises(expected_exception):
            resource.create_basic_order(_PORTFOLIO, _calculated_order())

    def test_raises_when_two_factor_not_configured(self) -> None:
        resource = OrdersResource(
            HttpClient(
                client=mock(httpx.Client), api_key=_API_KEY, bearer_token=_BEARER
            ),
            bearer_token_source=lambda: _BEARER,
        )
        with pytest.raises(RuntimeError, match="2FA client and bearer token source"):
            resource.create_basic_order(_PORTFOLIO, _calculated_order())

    def test_raises_when_bearer_source_not_configured(self) -> None:
        resource = OrdersResource(
            HttpClient(
                client=mock(httpx.Client), api_key=_API_KEY, bearer_token=_BEARER
            ),
            two_factor=mock(TwoFactorClient),
        )
        with pytest.raises(RuntimeError, match="2FA client and bearer token source"):
            resource.create_basic_order(_PORTFOLIO, _calculated_order())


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

    async def test_2fa_failure_propagates(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        two_fa = mock(AsyncTwoFactorClient)
        when(two_fa).acquire_approved_token(_BEARER).thenRaise(
            TwoFactorError("2FA approval timed out")
        )

        resource = _async_create_resource(raw, two_fa)
        with pytest.raises(TwoFactorError, match="timed out"):
            await resource.create_basic_order(_PORTFOLIO, _calculated_order())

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
            _CREATE_PATH,
            headers=_create_headers(),
            json=_calculated_order_body(),
            params=None,
        ).thenReturn(async_future(_make_error_response(message_key)))

        resource = _async_create_resource(raw, two_fa)
        with pytest.raises(expected_exception):
            await resource.create_basic_order(_PORTFOLIO, _calculated_order())

    async def test_raises_when_two_factor_not_configured(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        resource = AsyncOrders(
            AsyncHttpClient(client=raw, api_key=_API_KEY, bearer_token=_BEARER),
            bearer_token_source=lambda: _BEARER,
        )
        with pytest.raises(RuntimeError, match="2FA client and bearer token source"):
            await resource.create_basic_order(_PORTFOLIO, _calculated_order())

    async def test_raises_when_bearer_source_not_configured(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        resource = AsyncOrders(
            AsyncHttpClient(client=raw, api_key=_API_KEY, bearer_token=_BEARER),
            two_factor=mock(AsyncTwoFactorClient),
        )
        with pytest.raises(RuntimeError, match="2FA client and bearer token source"):
            await resource.create_basic_order(_PORTFOLIO, _calculated_order())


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
        from smartbroker_plus_api.resources.orders import _validate_path_segment

        with pytest.raises(ValueError, match="invalid characters"):
            _validate_path_segment(bad_id, "portfolio_id")

    @pytest.mark.parametrize(
        "good_id",
        ["P-1", "portfolio_123", "ABC", "123"],
    )
    def test_accepts_valid_portfolio_id(self, good_id: str) -> None:
        from smartbroker_plus_api.resources.orders import _validate_path_segment

        assert _validate_path_segment(good_id, "portfolio_id") == good_id
