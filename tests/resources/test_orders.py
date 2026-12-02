"""Tests for ``client.orders``."""

from typing import Optional

import pytest

from smartbroker_plus_sdk import (
    CalculatedOrder,
    CalculatedRealtimeOrder,
    CalculationRealtimeResponse,
    CalculationResponse,
    Order,
)
from smartbroker_plus_sdk import (
    OrderDirection,
    OrderDirectionFilter,
    OrderListFilters,
    OrderModel,
    OrderRequest,
    Orders,
    OrderStateScope,
)
from smartbroker_plus_sdk import (
    OrdersV2,
    RealtimeOrderRequest,
)
from tests._fake_broker import (
    FakeBroker,
)
from tests._order_fixtures import (
    depot_booking_json,
)
from tests._public_client import (
    async_wire_client,
    wire_client,
)
from tests._wire_shapes import (
    JsonObject,
    calculation_json,
    order_json,
    realtime_calculation_json,
)
from tests.resources._sent import (
    assert_sent_once,
    expect_request,
)

_PORTFOLIO = "P-1"
_ORDER_NUMBER = "ORD-001"
_CREATE_PATH = f"/b2b/api/v1/portfolios/{_PORTFOLIO}/orders/create/basic"
_CREATE_REALTIME_PATH = f"/b2b/api/v1/portfolios/{_PORTFOLIO}/orders/create/realtime"
_CANCEL_PATH = f"/b2b/api/v1/portfolios/{_PORTFOLIO}/orders/{_ORDER_NUMBER}"


def _calculation_response_json() -> JsonObject:
    return calculation_json(
        numbers=10.0,
        fees=[{"feeTypeLabel": "Transaction Fee", "feeInPaymentCurrency": "1.50"}],
    )


def _calculation_realtime_response_json() -> JsonObject:
    return realtime_calculation_json()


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


def _order_response_json() -> JsonObject:
    return order_json(id=12345, number=_ORDER_NUMBER, isin="US67066G1040")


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


def _mixed_page_response_json() -> dict[str, object]:
    return {
        "items": [_order_response_json(), depot_booking_json()],
        "size": 2,
        "total": 2,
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


class TestOrdersGetFacade:
    """Orders.get dispatches to portfolio- and account-scoped paths."""

    def test_get_portfolio_scope(self) -> None:
        broker = FakeBroker()
        expect_request(
            broker,
            "GET",
            "/b2b/api/v1/portfolios/P-1/orders/ORD-001",
            _single_order_response_json(),
        )

        result = wire_client(broker).orders.get("P-1", "ORD-001")

        assert isinstance(result, Orders)
        assert_sent_once(
            broker,
            "GET",
            "/b2b/api/v1/portfolios/P-1/orders/ORD-001",
        )

    @pytest.mark.asyncio
    async def test_get_portfolio_scope_async(self) -> None:
        broker = FakeBroker()
        expect_request(
            broker,
            "GET",
            "/b2b/api/v1/portfolios/P-1/orders/ORD-001",
            _single_order_response_json(),
        )

        result = await async_wire_client(broker).orders.get("P-1", "ORD-001")
        assert isinstance(result, Orders)

    def test_get_issues_single_request_and_returns_parsed_order(self) -> None:
        broker = FakeBroker()
        expect_request(
            broker,
            "GET",
            "/b2b/api/v1/portfolios/P-1/orders/ORD-001",
            _single_order_response_json(),
        )

        result = wire_client(broker).orders.get("P-1", "ORD-001")

        assert_sent_once(
            broker,
            "GET",
            "/b2b/api/v1/portfolios/P-1/orders/ORD-001",
        )
        assert result.items[0].isin == "US67066G1040"

    @pytest.mark.asyncio
    async def test_get_async_issues_single_request_and_returns_parsed_order(
        self,
    ) -> None:
        broker = FakeBroker()
        expect_request(
            broker,
            "GET",
            "/b2b/api/v1/portfolios/P-1/orders/ORD-001",
            _single_order_response_json(),
        )

        result = await async_wire_client(broker).orders.get("P-1", "ORD-001")

        assert_sent_once(
            broker,
            "GET",
            "/b2b/api/v1/portfolios/P-1/orders/ORD-001",
        )
        assert result.items[0].isin == "US67066G1040"


class TestOrdersListFacade:
    """Orders.list dispatches to v1 and v2 endpoints based on parameters."""

    def test_list_v1_portfolio_scope(self) -> None:
        broker = FakeBroker()
        expect_request(
            broker,
            "GET",
            "/b2b/api/v1/portfolios/P-1/orders/open",
            _orders_response_json(),
            params={"orderDirection": "ALL", "pageOffset": "1", "pageSize": "20"},
        )

        result = wire_client(broker).orders.list(
            "P-1",
            scope=OrderStateScope.OPEN,
            filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
        )

        assert isinstance(result, Orders)
        assert_sent_once(
            broker,
            "GET",
            "/b2b/api/v1/portfolios/P-1/orders/open",
            params={"orderDirection": "ALL", "pageOffset": "1", "pageSize": "20"},
        )

    def test_list_v2_account_scope_returns_ordersv2(self) -> None:
        broker = FakeBroker()
        expect_request(
            broker,
            "GET",
            "/b2b/api/v2/portfolios/P-1/account/ACC-9/orders/all",
            _orders_v2_response_json(),
            params={"orderDirection": "ALL", "pageOffset": "1", "pageSize": "20"},
        )

        result = wire_client(broker).orders.list(
            "P-1",
            scope=OrderStateScope.ALL,
            filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
            account_number="ACC-9",
            include_partial_executions=True,
        )

        assert isinstance(result, OrdersV2)
        assert result.partial_execution_summaries is not None
        assert_sent_once(
            broker,
            "GET",
            "/b2b/api/v2/portfolios/P-1/account/ACC-9/orders/all",
            params={"orderDirection": "ALL", "pageOffset": "1", "pageSize": "20"},
        )

    @pytest.mark.asyncio
    async def test_list_v2_account_scope_returns_ordersv2_async(self) -> None:
        broker = FakeBroker()
        expect_request(
            broker,
            "GET",
            "/b2b/api/v2/portfolios/P-1/account/ACC-9/orders/all",
            _orders_v2_response_json(),
            params={"orderDirection": "ALL", "pageOffset": "1", "pageSize": "20"},
        )

        result = await async_wire_client(broker).orders.list(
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
        broker = FakeBroker()
        expect_request(
            broker,
            "GET",
            "/b2b/api/v1/portfolios/P-1/orders/open",
            _orders_response_json(),
            params={"orderDirection": "ALL", "pageOffset": "1", "pageSize": "20"},
        )

        result = await async_wire_client(broker).orders.list(
            "P-1",
            scope=OrderStateScope.OPEN,
            filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
        )

        assert isinstance(result, Orders)


class TestOrdersListPageHoldingADepotBooking:
    """A page mixing a trade and a depot booking survives deserialization."""

    def test_list_returns_every_order_on_the_page(self) -> None:
        broker = FakeBroker()
        expect_request(
            broker,
            "GET",
            "/b2b/api/v1/portfolios/P-1/orders/all",
            _mixed_page_response_json(),
            params={"orderDirection": "ALL", "pageOffset": "1", "pageSize": "20"},
        )

        result = wire_client(broker).orders.list(
            "P-1",
            scope=OrderStateScope.ALL,
            filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
        )

        assert [item.number for item in result.items] == ["ORD-001", "BOOK-001"]
        assert result.items[1].exchange is None

    @pytest.mark.asyncio
    async def test_list_returns_every_order_on_the_page_async(self) -> None:
        broker = FakeBroker()
        expect_request(
            broker,
            "GET",
            "/b2b/api/v1/portfolios/P-1/orders/all",
            _mixed_page_response_json(),
            params={"orderDirection": "ALL", "pageOffset": "1", "pageSize": "20"},
        )

        result = await async_wire_client(broker).orders.list(
            "P-1",
            scope=OrderStateScope.ALL,
            filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
        )

        assert [item.number for item in result.items] == ["ORD-001", "BOOK-001"]
        assert result.items[1].exchange is None


class TestOrdersCalculateFacade:
    """Orders.calculate and Orders.calculate_realtime dispatch via helpers."""

    def test_calculate_calls_basic_path_with_serialized_body(self) -> None:
        broker = FakeBroker()
        expect_request(
            broker,
            "POST",
            "/b2b/api/v1/portfolios/P-1/orders/calculate/basic",
            _calculation_response_json(),
            json=_order_request_payload(),
        )

        result = wire_client(broker).orders.calculate("P-1", _basic_order_request())

        assert isinstance(result, CalculationResponse)
        assert_sent_once(
            broker,
            "POST",
            "/b2b/api/v1/portfolios/P-1/orders/calculate/basic",
            json=_order_request_payload(),
        )

    def test_calculate_realtime_calls_realtime_path(self) -> None:
        broker = FakeBroker()
        expect_request(
            broker,
            "POST",
            "/b2b/api/v1/portfolios/P-1/orders/calculate/realtime",
            _calculation_realtime_response_json(),
            json=_realtime_request_payload(),
        )

        result = wire_client(broker).orders.calculate_realtime(
            "P-1", _realtime_order_request()
        )
        assert isinstance(result, CalculationRealtimeResponse)

    @pytest.mark.asyncio
    async def test_calculate_async(self) -> None:
        broker = FakeBroker()
        expect_request(
            broker,
            "POST",
            "/b2b/api/v1/portfolios/P-1/orders/calculate/basic",
            _calculation_response_json(),
            json=_order_request_payload(),
        )

        result = await async_wire_client(broker).orders.calculate(
            "P-1", _basic_order_request()
        )
        assert isinstance(result, CalculationResponse)

    @pytest.mark.asyncio
    async def test_calculate_realtime_async(self) -> None:
        broker = FakeBroker()
        expect_request(
            broker,
            "POST",
            "/b2b/api/v1/portfolios/P-1/orders/calculate/realtime",
            _calculation_realtime_response_json(),
            json=_realtime_request_payload(),
        )

        result = await async_wire_client(broker).orders.calculate_realtime(
            "P-1", _realtime_order_request()
        )
        assert isinstance(result, CalculationRealtimeResponse)

    def test_calculate_realtime_sends_model_quote_in_payload(self) -> None:
        expected_payload = {**_realtime_request_payload(), "model": "QUOTE"}
        broker = FakeBroker()
        expect_request(
            broker,
            "POST",
            "/b2b/api/v1/portfolios/P-1/orders/calculate/realtime",
            _calculation_realtime_response_json(),
            json=expected_payload,
        )

        req = RealtimeOrderRequest(
            direction=OrderDirection.BUY,
            isin="US67066G1040",
            exchange="NAD",
            units=5.0,
            model=OrderModel.QUOTE,
        )
        result = wire_client(broker).orders.calculate_realtime("P-1", req)

        assert isinstance(result, CalculationRealtimeResponse)
        assert_sent_once(
            broker,
            "POST",
            "/b2b/api/v1/portfolios/P-1/orders/calculate/realtime",
            json=expected_payload,
        )

    @pytest.mark.asyncio
    async def test_calculate_realtime_async_sends_model_quote_in_payload(self) -> None:
        expected_payload = {**_realtime_request_payload(), "model": "QUOTE"}
        broker = FakeBroker()
        expect_request(
            broker,
            "POST",
            "/b2b/api/v1/portfolios/P-1/orders/calculate/realtime",
            _calculation_realtime_response_json(),
            json=expected_payload,
        )

        req = RealtimeOrderRequest(
            direction=OrderDirection.BUY,
            isin="US67066G1040",
            exchange="NAD",
            units=5.0,
            model=OrderModel.QUOTE,
        )
        result = await async_wire_client(broker).orders.calculate_realtime("P-1", req)

        assert isinstance(result, CalculationRealtimeResponse)
        assert_sent_once(
            broker,
            "POST",
            "/b2b/api/v1/portfolios/P-1/orders/calculate/realtime",
            json=expected_payload,
        )


class TestOrdersPlaceFacade:
    """Orders.place and Orders.place_realtime send through the bearer transport."""

    def test_place_sends_the_calculated_order(self) -> None:
        broker = FakeBroker()
        broker.on("POST", _CREATE_PATH, json=_order_response_json())

        result = wire_client(broker).orders.place(_PORTFOLIO, _calculated_order())

        assert isinstance(result, Order)
        assert_sent_once(broker, "POST", _CREATE_PATH, json=_calculated_order_body())

    def test_place_realtime_includes_customer_id(self) -> None:
        broker = FakeBroker()
        broker.on("POST", _CREATE_REALTIME_PATH, json=_order_response_json())

        wire_client(broker).orders.place_realtime(
            _PORTFOLIO, _calculated_realtime_order(), customer_id="CUST-1"
        )

        assert_sent_once(
            broker,
            "POST",
            _CREATE_REALTIME_PATH,
            json=_calculated_realtime_order_body(customer_id="CUST-1"),
        )

    @pytest.mark.asyncio
    async def test_place_sends_the_calculated_order_async(self) -> None:
        broker = FakeBroker()
        broker.on("POST", _CREATE_PATH, json=_order_response_json())

        result = await async_wire_client(broker).orders.place(
            _PORTFOLIO, _calculated_order()
        )

        assert isinstance(result, Order)
        assert_sent_once(broker, "POST", _CREATE_PATH, json=_calculated_order_body())

    @pytest.mark.asyncio
    async def test_place_realtime_async_includes_customer_id(self) -> None:
        broker = FakeBroker()
        broker.on("POST", _CREATE_REALTIME_PATH, json=_order_response_json())

        await async_wire_client(broker).orders.place_realtime(
            _PORTFOLIO, _calculated_realtime_order(), customer_id="CUST-1"
        )

        assert_sent_once(
            broker,
            "POST",
            _CREATE_REALTIME_PATH,
            json=_calculated_realtime_order_body(customer_id="CUST-1"),
        )


class TestOrdersCancelFacade:
    """Orders.cancel sends through the bearer transport."""

    def test_cancel_sends_a_delete(self) -> None:
        broker = FakeBroker()
        broker.on("DELETE", _CANCEL_PATH, json=None)

        wire_client(broker).orders.cancel(_PORTFOLIO, _ORDER_NUMBER)

        assert_sent_once(broker, "DELETE", _CANCEL_PATH)

    def test_cancel_validates_order_number(self) -> None:
        broker = FakeBroker()
        resource = wire_client(broker).orders
        with pytest.raises(ValueError, match="invalid characters"):
            resource.cancel(_PORTFOLIO, "../evil")
        assert broker.requests == []

    @pytest.mark.asyncio
    async def test_cancel_sends_a_delete_async(self) -> None:
        broker = FakeBroker()
        broker.on("DELETE", _CANCEL_PATH, json=None)

        await async_wire_client(broker).orders.cancel(_PORTFOLIO, _ORDER_NUMBER)

        assert_sent_once(broker, "DELETE", _CANCEL_PATH)
