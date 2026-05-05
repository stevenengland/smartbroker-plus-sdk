"""Unit tests for the _orders_requests pure helper module."""

import dataclasses

import pytest

from smartbroker_plus_sdk._models._common import OrderDirectionFilter, OrderStateScope
from smartbroker_plus_sdk._resources import _orders_requests as req
from smartbroker_plus_sdk._resources._request import ResourceRequest


def test_calculate_basic_path_includes_portfolio_id() -> None:
    assert (
        req.calculate_basic_path("P-1")
        == "/b2b/api/v1/portfolios/P-1/orders/calculate/basic"
    )


def test_calculate_realtime_path_includes_portfolio_id() -> None:
    assert (
        req.calculate_realtime_path("P-1")
        == "/b2b/api/v1/portfolios/P-1/orders/calculate/realtime"
    )


def test_create_basic_path_includes_portfolio_id() -> None:
    assert (
        req.create_basic_path("P-1") == "/b2b/api/v1/portfolios/P-1/orders/create/basic"
    )


def test_create_realtime_path_includes_portfolio_id() -> None:
    assert (
        req.create_realtime_path("P-1")
        == "/b2b/api/v1/portfolios/P-1/orders/create/realtime"
    )


def test_calculate_basic_path_rejects_malicious_portfolio_id() -> None:
    with pytest.raises(ValueError, match="invalid characters"):
        req.calculate_basic_path("../evil")


def test_get_order_path_portfolio_only() -> None:
    assert (
        req.get_order_path("P-1", "ORD-1") == "/b2b/api/v1/portfolios/P-1/orders/ORD-1"
    )


def test_get_order_path_with_account() -> None:
    assert (
        req.get_order_path("P-1", "ORD-1", account_number="ACC-9")
        == "/b2b/api/v1/portfolios/P-1/account/ACC-9/orders/ORD-1"
    )


def test_get_order_path_validates_order_number() -> None:
    with pytest.raises(ValueError, match="invalid characters"):
        req.get_order_path("P-1", "../evil")


def test_get_order_path_validates_account_number() -> None:
    with pytest.raises(ValueError, match="invalid characters"):
        req.get_order_path("P-1", "ORD-1", account_number="../evil")


def test_list_orders_path_v1_portfolio_scope() -> None:
    path = req.list_orders_path("P-1", scope=OrderStateScope.OPEN)
    assert path == "/b2b/api/v1/portfolios/P-1/orders/open"


def test_list_orders_path_v1_account_scope() -> None:
    path = req.list_orders_path(
        "P-1", scope=OrderStateScope.EXECUTED, account_number="ACC-9"
    )
    assert path == "/b2b/api/v1/portfolios/P-1/account/ACC-9/orders/executed"


def test_list_orders_path_v2_when_partial_executions_requested() -> None:
    path = req.list_orders_path(
        "P-1", scope=OrderStateScope.ALL, include_partial_executions=True
    )
    assert path == "/b2b/api/v2/portfolios/P-1/orders/all"


def test_list_orders_path_rejects_partial_executions_with_account() -> None:
    with pytest.raises(
        ValueError,
        match="include_partial_executions=True is not supported with account_number",
    ):
        req.list_orders_path(
            "P-1",
            scope=OrderStateScope.OPEN,
            account_number="ACC-9",
            include_partial_executions=True,
        )


def test_list_orders_path_validates_portfolio_id() -> None:
    with pytest.raises(ValueError, match="invalid characters"):
        req.list_orders_path("../evil", scope=OrderStateScope.OPEN)


from smartbroker_plus_sdk import (
    CalculatedOrder,
    CalculatedRealtimeOrder,
    OrderDirection,
    OrderModel,
    OrderRequest,
    RealtimeOrderRequest,
)


def _basic_order_request() -> OrderRequest:
    return OrderRequest(
        direction=OrderDirection.BUY,
        isin="US67066G1040",
        exchange="NAD",
        model=OrderModel.MARKET,
        units=10.0,
    )


def _calc_order_data() -> dict[str, object]:
    return {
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
    }


def test_serialize_order_request_uses_aliases_and_omits_none() -> None:
    body = req.serialize_order_request(_basic_order_request())
    assert body == {
        "direction": "BUY",
        "isin": "US67066G1040",
        "exchange": "NAD",
        "model": "MARKET",
        "units": 10.0,
    }


def test_serialize_realtime_request_uses_aliases() -> None:
    body = req.serialize_realtime_request(
        RealtimeOrderRequest(
            direction=OrderDirection.BUY,
            isin="US67066G1040",
            exchange="NAD",
            units=5.0,
        )
    )
    assert body == {
        "direction": "BUY",
        "isin": "US67066G1040",
        "exchange": "NAD",
        "units": 5.0,
    }


def test_serialize_calculated_wraps_order_data() -> None:
    calc = CalculatedOrder.model_validate(_calc_order_data())
    body = req.serialize_calculated(calc)
    assert body == {"orderData": _calc_order_data()}


def _realtime_order_data() -> dict[str, object]:
    return {
        "depotNumber": "D-1",
        "accountNumberForPayment": "ACC-1",
        "transactionDirection": "BUY",
        "isin": "US67066G1040",
        "securityIdentifier": "SEC-1",
        "custodyCountry": "DE",
        "exchange": "NAD",
        "tradeCurrency": "EUR",
        "exanteRequestid": "req-abc",
        "buyingPower": "10000.00",
        "transactionNumber": "TXN-1",
        "numbers": 5.0,
        "realtimePrice": 135.5,
        "quotation": "UNIT",
    }


def test_serialize_calculated_realtime_includes_customer_id_when_set() -> None:
    data = _realtime_order_data()
    calc = CalculatedRealtimeOrder.model_validate(data)
    body = req.serialize_calculated_realtime(calc, customer_id="CUST-1")
    assert body == {"orderData": data, "customerId": "CUST-1"}


def test_serialize_calculated_realtime_omits_customer_id_when_none() -> None:
    data = _realtime_order_data()
    calc = CalculatedRealtimeOrder.model_validate(data)
    body = req.serialize_calculated_realtime(calc)
    assert body == {"orderData": data}


def test_order_list_filters_lives_in_requests_module() -> None:
    from dataclasses import is_dataclass

    assert hasattr(req, "OrderListFilters")
    assert is_dataclass(req.OrderListFilters)


def test_build_list_params_lives_in_requests_module() -> None:
    assert callable(req.build_list_params)


def test_default_filters_send_page_offset_1_on_wire() -> None:
    filters = req.OrderListFilters(order_direction=OrderDirectionFilter.ALL)
    params = req.build_list_params(filters)
    assert params["pageOffset"] == "1"
    assert params["pageSize"] == "20"


class TestBuildListOrdersRequest:
    def test_builds_v1_portfolio_scope(self) -> None:
        r = req.build_list_orders_request(
            "P-1",
            scope=OrderStateScope.OPEN,
            filters=req.OrderListFilters(order_direction=OrderDirectionFilter.ALL),
        )
        assert r == ResourceRequest(
            method="GET",
            path="/b2b/api/v1/portfolios/P-1/orders/open",
            query_params={"orderDirection": "ALL", "pageOffset": "1", "pageSize": "20"},
        )

    def test_builds_v2_with_partial_executions(self) -> None:
        r = req.build_list_orders_request(
            "P-1",
            scope=OrderStateScope.ALL,
            filters=req.OrderListFilters(order_direction=OrderDirectionFilter.ALL),
            include_partial_executions=True,
        )
        assert r.path == "/b2b/api/v2/portfolios/P-1/orders/all"
        assert r.method == "GET"

    def test_builds_v1_account_scope(self) -> None:
        r = req.build_list_orders_request(
            "P-1",
            scope=OrderStateScope.EXECUTED,
            filters=req.OrderListFilters(order_direction=OrderDirectionFilter.ALL),
            account_number="ACC-9",
        )
        assert r.path == "/b2b/api/v1/portfolios/P-1/account/ACC-9/orders/executed"

    def test_rejects_partial_executions_with_account(self) -> None:
        with pytest.raises(ValueError, match="not supported with account_number"):
            req.build_list_orders_request(
                "P-1",
                scope=OrderStateScope.OPEN,
                filters=req.OrderListFilters(order_direction=OrderDirectionFilter.ALL),
                account_number="ACC-9",
                include_partial_executions=True,
            )

    def test_descriptor_is_frozen(self) -> None:
        r = req.build_list_orders_request(
            "P-1",
            scope=OrderStateScope.OPEN,
            filters=req.OrderListFilters(order_direction=OrderDirectionFilter.ALL),
        )
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(r, "method", "POST")


class TestBuildGetOrderRequest:
    def test_builds_portfolio_scope(self) -> None:
        r = req.build_get_order_request("P-1", "ORD-1")
        assert r == ResourceRequest(
            method="GET", path="/b2b/api/v1/portfolios/P-1/orders/ORD-1"
        )

    def test_builds_account_scope(self) -> None:
        r = req.build_get_order_request("P-1", "ORD-1", account_number="ACC-9")
        assert r.path == "/b2b/api/v1/portfolios/P-1/account/ACC-9/orders/ORD-1"

    def test_validates_order_number(self) -> None:
        with pytest.raises(ValueError, match="invalid characters"):
            req.build_get_order_request("P-1", "../evil")

    def test_descriptor_is_frozen(self) -> None:
        r = req.build_get_order_request("P-1", "ORD-1")
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(r, "path", "/other")


class TestBuildCalculateRequest:
    def test_builds_descriptor(self) -> None:
        r = req.build_calculate_request("P-1", _basic_order_request())
        assert r.method == "POST"
        assert r.path == "/b2b/api/v1/portfolios/P-1/orders/calculate/basic"
        assert r.json_body == {
            "direction": "BUY",
            "isin": "US67066G1040",
            "exchange": "NAD",
            "model": "MARKET",
            "units": 10.0,
        }

    def test_validates_portfolio_id(self) -> None:
        with pytest.raises(ValueError, match="invalid characters"):
            req.build_calculate_request("../evil", _basic_order_request())

    def test_descriptor_is_frozen(self) -> None:
        r = req.build_calculate_request("P-1", _basic_order_request())
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(r, "method", "GET")


class TestBuildCalculateRealtimeRequest:
    def test_builds_descriptor(self) -> None:
        r = req.build_calculate_realtime_request(
            "P-1",
            RealtimeOrderRequest(
                direction=OrderDirection.BUY,
                isin="US67066G1040",
                exchange="NAD",
                units=5.0,
            ),
        )
        assert r.method == "POST"
        assert r.path == "/b2b/api/v1/portfolios/P-1/orders/calculate/realtime"
        assert r.json_body == {
            "direction": "BUY",
            "isin": "US67066G1040",
            "exchange": "NAD",
            "units": 5.0,
        }

    def test_descriptor_is_frozen(self) -> None:
        r = req.build_calculate_realtime_request(
            "P-1",
            RealtimeOrderRequest(
                direction=OrderDirection.BUY, isin="X", exchange="Y", units=1.0
            ),
        )
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(r, "method", "GET")


class TestBuildPlaceRequest:
    def test_builds_descriptor(self) -> None:
        calc = CalculatedOrder.model_validate(_calc_order_data())
        r = req.build_place_request("P-1", calc)
        assert r.method == "POST"
        assert r.path == "/b2b/api/v1/portfolios/P-1/orders/create/basic"
        assert r.json_body == {"orderData": _calc_order_data()}

    def test_validates_portfolio_id(self) -> None:
        calc = CalculatedOrder.model_validate(_calc_order_data())
        with pytest.raises(ValueError, match="invalid characters"):
            req.build_place_request("../evil", calc)

    def test_descriptor_is_frozen(self) -> None:
        calc = CalculatedOrder.model_validate(_calc_order_data())
        r = req.build_place_request("P-1", calc)
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(r, "path", "/other")


class TestBuildPlaceRealtimeRequest:
    def test_builds_descriptor_without_customer_id(self) -> None:
        calc = CalculatedRealtimeOrder.model_validate(_realtime_order_data())
        r = req.build_place_realtime_request("P-1", calc)
        assert r.method == "POST"
        assert r.path == "/b2b/api/v1/portfolios/P-1/orders/create/realtime"
        assert r.json_body == {"orderData": _realtime_order_data()}

    def test_builds_descriptor_with_customer_id(self) -> None:
        calc = CalculatedRealtimeOrder.model_validate(_realtime_order_data())
        r = req.build_place_realtime_request("P-1", calc, customer_id="CUST-1")
        assert r.json_body == {
            "orderData": _realtime_order_data(),
            "customerId": "CUST-1",
        }

    def test_descriptor_is_frozen(self) -> None:
        calc = CalculatedRealtimeOrder.model_validate(_realtime_order_data())
        r = req.build_place_realtime_request("P-1", calc)
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(r, "method", "GET")


class TestBuildCancelRequest:
    def test_builds_descriptor(self) -> None:
        r = req.build_cancel_request("P-1", "ORD-1")
        assert r == ResourceRequest(
            method="DELETE", path="/b2b/api/v1/portfolios/P-1/orders/ORD-1"
        )

    def test_validates_order_number(self) -> None:
        with pytest.raises(ValueError, match="invalid characters"):
            req.build_cancel_request("P-1", "../evil")

    def test_descriptor_is_frozen(self) -> None:
        r = req.build_cancel_request("P-1", "ORD-1")
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(r, "method", "GET")
