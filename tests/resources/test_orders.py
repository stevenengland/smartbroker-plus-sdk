"""Tests for the Orders resource."""

from typing import cast

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_api.models.common import OrderDirection, OrderModel
from smartbroker_plus_api.models.orders import (
    CalculationRealtimeResponse,
    CalculationResponse,
    OrderRequest,
    RealtimeOrderRequest,
)
from smartbroker_plus_api.resources.orders import (
    AsyncOrders,
    Orders as OrdersResource,
)
from smartbroker_plus_api.transport.http_client import AsyncHttpClient, HttpClient
from tests.transport.conftest import async_future


def _make_response(json_body: object) -> httpx.Response:
    return httpx.Response(
        200,
        json=json_body,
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


def _realtime_order_request() -> RealtimeOrderRequest:
    return RealtimeOrderRequest(
        direction=OrderDirection.BUY,
        isin="US67066G1040",
        exchange="NAD",
        units=5.0,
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
# Async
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
