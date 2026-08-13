"""Unit tests for the _orders_requests pure helper module."""

import dataclasses

import pytest

from smartbroker_plus_sdk import OrderDirectionFilter, OrderStateScope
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


def test_get_order_by_internal_id_path_renders_the_int_id() -> None:
    assert (
        req.get_order_by_internal_id_path("P-1", 8243697)
        == "/b2b/api/v1/portfolios/P-1/orders/byid/8243697"
    )


def test_get_order_by_internal_id_path_validates_portfolio_id() -> None:
    with pytest.raises(ValueError, match="invalid characters"):
        req.get_order_by_internal_id_path("../evil", 8243697)


def test_get_order_by_internal_id_path_rejects_an_empty_portfolio_id() -> None:
    with pytest.raises(ValueError, match="invalid characters"):
        req.get_order_by_internal_id_path("", 8243697)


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


def test_list_orders_path_v2_account_scope() -> None:
    path = req.list_orders_path(
        "P-1",
        scope=OrderStateScope.OPEN,
        account_number="ACC-9",
        include_partial_executions=True,
    )
    assert path == "/b2b/api/v2/portfolios/P-1/account/ACC-9/orders/open"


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


def test_caller_supplied_paging_reaches_the_wire_verbatim() -> None:
    """A single-page call forwards the caller's offset; only ``iter_all`` computes one.

    Offset 1 is a fixed point under any offset arithmetic, so the default
    case above cannot tell forwarding apart from a transformation.
    """
    filters = req.OrderListFilters(
        order_direction=OrderDirectionFilter.ALL,
        paging=Paging(page_offset=7, page_size=50),
    )
    params = req.build_list_params(filters)
    assert params["pageOffset"] == "7"
    assert params["pageSize"] == "50"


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

    def test_builds_v2_account_scope(self) -> None:
        descriptor = req.build_list_orders_request(
            "P-1",
            scope=OrderStateScope.OPEN,
            filters=req.OrderListFilters(order_direction=OrderDirectionFilter.ALL),
            account_number="ACC-9",
            include_partial_executions=True,
        )
        assert descriptor.path == "/b2b/api/v2/portfolios/P-1/account/ACC-9/orders/open"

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


from smartbroker_plus_sdk import (
    CalculationRealtimeResponse,
    CalculationResponse,
    Order,
    Orders,
    OrdersV2,
    Paging,
)


def _all_filters() -> "req.OrderListFilters":
    return req.OrderListFilters(order_direction=OrderDirectionFilter.ALL)


class TestPrepareList:
    def test_selects_v1_model_and_path_when_partial_executions_false(self) -> None:
        descriptor, model = req.prepare_list(
            "P-1", scope=OrderStateScope.OPEN, filters=_all_filters()
        )
        assert model is Orders
        assert descriptor.method == "GET"
        assert descriptor.path == "/b2b/api/v1/portfolios/P-1/orders/open"

    def test_selects_v2_model_and_path_when_partial_executions_true(self) -> None:
        descriptor, model = req.prepare_list(
            "P-1",
            scope=OrderStateScope.ALL,
            filters=_all_filters(),
            include_partial_executions=True,
        )
        assert model is OrdersV2
        assert descriptor.path == "/b2b/api/v2/portfolios/P-1/orders/all"

    def test_v1_account_scoped_path(self) -> None:
        descriptor, model = req.prepare_list(
            "P-1",
            scope=OrderStateScope.EXECUTED,
            filters=_all_filters(),
            account_number="ACC-9",
        )
        assert model is Orders
        assert (
            descriptor.path
            == "/b2b/api/v1/portfolios/P-1/account/ACC-9/orders/executed"
        )

    def test_v2_account_scoped_path(self) -> None:
        descriptor, model = req.prepare_list(
            "P-1",
            scope=OrderStateScope.OPEN,
            filters=_all_filters(),
            account_number="ACC-9",
            include_partial_executions=True,
        )
        assert model is OrdersV2
        assert descriptor.path == "/b2b/api/v2/portfolios/P-1/account/ACC-9/orders/open"


class TestPrepareGet:
    def test_returns_request_and_orders_model(self) -> None:
        descriptor, model = req.prepare_get("P-1", "ORD-1")
        assert model is Orders
        assert descriptor == ResourceRequest(
            method="GET", path="/b2b/api/v1/portfolios/P-1/orders/ORD-1"
        )

    def test_account_scoped_path(self) -> None:
        descriptor, model = req.prepare_get("P-1", "ORD-1", account_number="ACC-9")
        assert model is Orders
        assert (
            descriptor.path == "/b2b/api/v1/portfolios/P-1/account/ACC-9/orders/ORD-1"
        )


class TestPrepareGetByInternalId:
    def test_returns_request_and_the_bare_order_model(self) -> None:
        descriptor, model = req.prepare_get_by_internal_id("P-1", 8243697)
        assert model is Order
        assert descriptor == ResourceRequest(
            method="GET", path="/b2b/api/v1/portfolios/P-1/orders/byid/8243697"
        )


class TestPrepareCalculate:
    def test_returns_request_and_calculation_response(self) -> None:
        descriptor, model = req.prepare_calculate("P-1", _basic_order_request())
        assert model is CalculationResponse
        assert descriptor.method == "POST"
        assert descriptor.path == "/b2b/api/v1/portfolios/P-1/orders/calculate/basic"
        assert descriptor.json_body == {
            "direction": "BUY",
            "isin": "US67066G1040",
            "exchange": "NAD",
            "model": "MARKET",
            "units": 10.0,
        }


class TestPrepareCalculateRealtime:
    def test_returns_request_and_realtime_calculation_response(self) -> None:
        descriptor, model = req.prepare_calculate_realtime(
            "P-1",
            RealtimeOrderRequest(
                direction=OrderDirection.BUY,
                isin="US67066G1040",
                exchange="NAD",
                units=5.0,
            ),
        )
        assert model is CalculationRealtimeResponse
        assert descriptor.method == "POST"
        assert descriptor.path == "/b2b/api/v1/portfolios/P-1/orders/calculate/realtime"


class TestPreparePlace:
    def test_returns_request_and_order_model(self) -> None:
        calc = CalculatedOrder.model_validate(_calc_order_data())
        descriptor, model = req.prepare_place("P-1", calc)
        assert model is Order
        assert descriptor.method == "POST"
        assert descriptor.path == "/b2b/api/v1/portfolios/P-1/orders/create/basic"
        assert descriptor.json_body == {"orderData": _calc_order_data()}


class TestPreparePlaceRealtime:
    def test_returns_request_and_order_model_without_customer_id(self) -> None:
        calc = CalculatedRealtimeOrder.model_validate(_realtime_order_data())
        descriptor, model = req.prepare_place_realtime("P-1", calc)
        assert model is Order
        assert descriptor.path == "/b2b/api/v1/portfolios/P-1/orders/create/realtime"
        assert descriptor.json_body == {"orderData": _realtime_order_data()}

    def test_includes_customer_id_when_set(self) -> None:
        calc = CalculatedRealtimeOrder.model_validate(_realtime_order_data())
        descriptor, _ = req.prepare_place_realtime("P-1", calc, customer_id="CUST-1")
        assert descriptor.json_body == {
            "orderData": _realtime_order_data(),
            "customerId": "CUST-1",
        }


class TestPrepareCancel:
    def test_returns_delete_request(self) -> None:
        descriptor, model = req.prepare_cancel("P-1", "ORD-1")
        assert descriptor == ResourceRequest(
            method="DELETE", path="/b2b/api/v1/portfolios/P-1/orders/ORD-1"
        )
        assert model is None

    def test_validates_order_number(self) -> None:
        with pytest.raises(ValueError, match="invalid characters"):
            req.prepare_cancel("P-1", "../evil")


class TestIterAllPaging:
    def test_rejects_caller_preset_paging(self) -> None:
        filters = req.OrderListFilters(
            order_direction=OrderDirectionFilter.ALL,
            paging=Paging(page_offset=3, page_size=50),
        )
        with pytest.raises(ValueError, match="filters.paging must be the default"):
            req.check_iter_all_paging(filters)

    def test_accepts_default_paging(self) -> None:
        req.check_iter_all_paging(_all_filters())

    def test_page_filters_set_offset_and_size(self) -> None:
        page = req.iter_all_page_filters(_all_filters(), page_ordinal=2, page_size=100)
        assert page.paging == Paging(page_offset=101, page_size=100)
        assert page.order_direction == OrderDirectionFilter.ALL

    def test_page_filters_preserve_other_fields(self) -> None:
        base = req.OrderListFilters(
            order_direction=OrderDirectionFilter.ALL, isin="US67066G1040"
        )
        page = req.iter_all_page_filters(base, page_ordinal=1, page_size=20)
        assert page.isin == "US67066G1040"

    def test_per_page_request_sequence_advances_by_page_size(self) -> None:
        offsets = []
        for n in (1, 2, 3):
            page = req.build_list_orders_request(
                "P-1",
                scope=OrderStateScope.OPEN,
                filters=req.iter_all_page_filters(
                    _all_filters(), page_ordinal=n, page_size=100
                ),
            )
            assert page.query_params is not None
            offsets.append(page.query_params["pageOffset"])
        assert offsets == ["1", "101", "201"]
