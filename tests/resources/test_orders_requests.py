"""Unit tests for the _orders_requests pure helper module."""

import pytest

from smartbroker_plus_api._models._common import OrderStateScope
from smartbroker_plus_api._resources import _orders_requests as req


def test_calculate_basic_path_includes_portfolio_id() -> None:
    assert (
        req.calculate_basic_path("P-1") == "/v1/portfolios/P-1/orders/calculate/basic"
    )


def test_calculate_realtime_path_includes_portfolio_id() -> None:
    assert (
        req.calculate_realtime_path("P-1")
        == "/v1/portfolios/P-1/orders/calculate/realtime"
    )


def test_create_basic_path_includes_portfolio_id() -> None:
    assert req.create_basic_path("P-1") == "/v1/portfolios/P-1/orders/create/basic"


def test_create_realtime_path_includes_portfolio_id() -> None:
    assert (
        req.create_realtime_path("P-1") == "/v1/portfolios/P-1/orders/create/realtime"
    )


def test_calculate_basic_path_rejects_malicious_portfolio_id() -> None:
    with pytest.raises(ValueError, match="invalid characters"):
        req.calculate_basic_path("../evil")


def test_get_order_path_portfolio_only() -> None:
    assert req.get_order_path("P-1", "ORD-1") == "/v1/portfolios/P-1/orders/ORD-1"


def test_get_order_path_with_account() -> None:
    assert (
        req.get_order_path("P-1", "ORD-1", account_id="ACC-9")
        == "/v1/portfolios/P-1/account/ACC-9/orders/ORD-1"
    )


def test_get_order_path_validates_order_number() -> None:
    with pytest.raises(ValueError, match="invalid characters"):
        req.get_order_path("P-1", "../evil")


def test_get_order_path_validates_account_id() -> None:
    with pytest.raises(ValueError, match="invalid characters"):
        req.get_order_path("P-1", "ORD-1", account_id="../evil")


def test_list_orders_path_v1_portfolio_scope() -> None:
    path = req.list_orders_path("P-1", scope=OrderStateScope.OPEN)
    assert path == "/v1/portfolios/P-1/orders/open"


def test_list_orders_path_v1_account_scope() -> None:
    path = req.list_orders_path(
        "P-1", scope=OrderStateScope.EXECUTED, account_id="ACC-9"
    )
    assert path == "/v1/portfolios/P-1/account/ACC-9/orders/executed"


def test_list_orders_path_v2_when_partial_executions_requested() -> None:
    path = req.list_orders_path(
        "P-1", scope=OrderStateScope.ALL, include_partial_executions=True
    )
    assert path == "/v2/portfolios/P-1/orders/all"


def test_list_orders_path_rejects_partial_executions_with_account() -> None:
    with pytest.raises(
        ValueError,
        match="include_partial_executions=True is not supported with account_id",
    ):
        req.list_orders_path(
            "P-1",
            scope=OrderStateScope.OPEN,
            account_id="ACC-9",
            include_partial_executions=True,
        )


def test_list_orders_path_validates_portfolio_id() -> None:
    with pytest.raises(ValueError, match="invalid characters"):
        req.list_orders_path("../evil", scope=OrderStateScope.OPEN)


from smartbroker_plus_api import (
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
