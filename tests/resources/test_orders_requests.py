"""What each Orders call puts on the wire, and which model it hands back.

Every test drives the public client over ``httpx.MockTransport`` and reads the
recorded request: method, path, encoded query and JSON body. The response
model an endpoint is parsed into is observed as the type the call returns.
"""

from datetime import date

import httpx
import pytest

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
    Orders,
    OrderState,
    OrderStateScope,
    OrdersV2,
    Paging,
    RealtimeOrderRequest,
)
from smartbroker_plus_sdk import (
    SmartbrokerClient,
    SortDirection,
)
from tests._fake_broker import (
    FakeBroker,
)
from tests._public_client import (
    wire_client,
)
from tests._recorded_requests import (
    json_of,
)
from tests._wire_shapes import (
    JsonObject,
    calculated_order_json,
    order_json,
    realtime_calculation_json,
)

_PORTFOLIO = "P-1"
_ACCOUNT = "ACC-9"
_ORDER_NUMBER = "ORD-1"
_INTERNAL_ID = 8243697
_V1 = f"/b2b/api/v1/portfolios/{_PORTFOLIO}"
_V2 = f"/b2b/api/v2/portfolios/{_PORTFOLIO}"
_UNSAFE = "../evil"
_INVALID = "invalid characters"


def _order_json(number: str = _ORDER_NUMBER) -> JsonObject:
    return order_json(id=_INTERNAL_ID, number=number)


def _orders_page(rows: list[JsonObject], total: int) -> JsonObject:
    return {"items": rows, "size": len(rows), "total": total}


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


def _calc_order_data() -> JsonObject:
    return calculated_order_json(numbers=10.0)


def _realtime_order_data() -> JsonObject:
    order_data = realtime_calculation_json(exanteRequestid="req-abc")["orderData"]
    assert isinstance(order_data, dict)
    return order_data


def _all_filters(paging: Paging | None = None) -> OrderListFilters:
    if paging is None:
        return OrderListFilters(order_direction=OrderDirectionFilter.ALL)
    return OrderListFilters(order_direction=OrderDirectionFilter.ALL, paging=paging)


def _only(broker: FakeBroker) -> httpx.Request:
    assert len(broker.requests) == 1
    return broker.requests[0]


def _serving(
    method: str, path: str, body: object = None, status: int = 200
) -> tuple[SmartbrokerClient, FakeBroker]:
    broker = FakeBroker()
    if body is None:
        broker.on(method, path, status=status)
    else:
        broker.on(method, path, status=status, json=body)
    return wire_client(broker), broker


def _listing(path: str) -> tuple[SmartbrokerClient, FakeBroker]:
    return _serving("GET", path, _orders_page([_order_json()], 1))


def _refusing_client() -> tuple[SmartbrokerClient, FakeBroker]:
    broker = FakeBroker()
    return wire_client(broker), broker


def _list(
    client: SmartbrokerClient,
    scope: OrderStateScope,
    account: str | None,
    partial: bool,
) -> Orders | OrdersV2:
    """List with a runtime flag; ``list`` overloads only on the literal."""
    if partial:
        return client.orders.list(
            _PORTFOLIO,
            scope=scope,
            filters=_all_filters(),
            account_number=account,
            include_partial_executions=True,
        )
    return client.orders.list(
        _PORTFOLIO, scope=scope, filters=_all_filters(), account_number=account
    )


class TestList:
    @pytest.mark.parametrize(
        ("scope", "account", "partial", "path", "model"),
        [
            (OrderStateScope.OPEN, None, False, f"{_V1}/orders/open", Orders),
            (
                OrderStateScope.EXECUTED,
                _ACCOUNT,
                False,
                f"{_V1}/account/{_ACCOUNT}/orders/executed",
                Orders,
            ),
            (OrderStateScope.ALL, None, True, f"{_V2}/orders/all", OrdersV2),
            (
                OrderStateScope.OPEN,
                _ACCOUNT,
                True,
                f"{_V2}/account/{_ACCOUNT}/orders/open",
                OrdersV2,
            ),
        ],
        ids=["v1-portfolio", "v1-account", "v2-portfolio", "v2-account"],
    )
    def test_routes_by_scope_account_and_partial_executions(
        self,
        scope: OrderStateScope,
        account: str | None,
        partial: bool,
        path: str,
        model: type[Orders] | type[OrdersV2],
    ) -> None:
        client, broker = _listing(path)

        page = _list(client, scope, account, partial)

        request = _only(broker)
        assert request.method == "GET"
        assert request.url.path == path
        assert isinstance(page, model)

    def test_default_filters_send_direction_and_first_page(self) -> None:
        client, broker = _listing(f"{_V1}/orders/open")

        client.orders.list(
            _PORTFOLIO, scope=OrderStateScope.OPEN, filters=_all_filters()
        )

        assert _only(broker).url.params.multi_items() == [
            ("orderDirection", "ALL"),
            ("pageOffset", "1"),
            ("pageSize", "20"),
        ]

    def test_caller_supplied_paging_reaches_the_wire_verbatim(self) -> None:
        """A single-page call forwards the caller's offset; only ``iter_all`` computes one.

        Offset 1 is a fixed point under any offset arithmetic, so the default
        case above cannot tell forwarding apart from a transformation.
        """
        client, broker = _listing(f"{_V1}/orders/open")

        client.orders.list(
            _PORTFOLIO,
            scope=OrderStateScope.OPEN,
            filters=_all_filters(Paging(page_offset=7, page_size=50)),
        )

        params = _only(broker).url.params
        assert params["pageOffset"] == "7"
        assert params["pageSize"] == "50"

    def test_every_filter_is_encoded_into_the_query(self) -> None:
        client, broker = _listing(f"{_V1}/orders/all")
        filters = OrderListFilters(
            order_direction=OrderDirectionFilter.ALL,
            order_states=[OrderState.OPEN, OrderState.EXECUTED],
            number=_ORDER_NUMBER,
            isin="US67066G1040",
            exchange="NAD",
            from_date=date(2026, 1, 2),
            to_date=date(2026, 3, 4),
            sort_direction=SortDirection.DESC,
            sort_columns=["creationDateTime", "number"],
        )

        client.orders.list(_PORTFOLIO, scope=OrderStateScope.ALL, filters=filters)

        assert _only(broker).url.params.multi_items() == [
            ("orderDirection", "ALL"),
            ("orderStates", "OPEN"),
            ("orderStates", "EXECUTED"),
            ("number", _ORDER_NUMBER),
            ("isin", "US67066G1040"),
            ("exchange", "NAD"),
            ("from", "2026-01-02"),
            ("to", "2026-03-04"),
            ("pageOffset", "1"),
            ("pageSize", "20"),
            ("sortDirection", "DESC"),
            ("sortColumns", "creationDateTime"),
            ("sortColumns", "number"),
        ]

    def test_rejects_an_unsafe_portfolio_id_before_any_request(self) -> None:
        client, broker = _refusing_client()

        with pytest.raises(ValueError, match=_INVALID):
            client.orders.list(
                _UNSAFE, scope=OrderStateScope.OPEN, filters=_all_filters()
            )
        assert broker.requests == []

    @pytest.mark.parametrize("partial", [False, True], ids=["v1", "v2"])
    def test_rejects_an_unsafe_account_number_before_any_request(
        self, partial: bool
    ) -> None:
        client, broker = _refusing_client()

        with pytest.raises(ValueError, match=_INVALID):
            _list(client, OrderStateScope.OPEN, _UNSAFE, partial)
        assert broker.requests == []


class TestIterAll:
    def test_page_requests_advance_the_row_cursor_by_page_size(self) -> None:
        rows = [_order_json(f"ORD-{index}") for index in range(250)]
        broker = FakeBroker()
        pager = broker.paged("GET", f"{_V1}/orders/open", rows, envelope=_orders_page)
        client = wire_client(broker)

        orders = list(
            client.orders.iter_all(
                _PORTFOLIO,
                scope=OrderStateScope.OPEN,
                filters=_all_filters(),
                page_size=100,
            )
        )

        assert pager.offsets == [1, 101, 201]
        assert len(orders) == len(rows)


class TestGet:
    @pytest.mark.parametrize(
        ("account", "path"),
        [
            (None, f"{_V1}/orders/{_ORDER_NUMBER}"),
            (_ACCOUNT, f"{_V1}/account/{_ACCOUNT}/orders/{_ORDER_NUMBER}"),
        ],
        ids=["portfolio", "account"],
    )
    def test_gets_the_order_wrapper(self, account: str | None, path: str) -> None:
        client, broker = _listing(path)

        result = client.orders.get(_PORTFOLIO, _ORDER_NUMBER, account_number=account)

        request = _only(broker)
        assert request.method == "GET"
        assert request.url.path == path
        assert request.url.params.multi_items() == []
        assert isinstance(result, Orders)

    @pytest.mark.parametrize(
        ("order_number", "account"),
        [(_UNSAFE, None), (_ORDER_NUMBER, _UNSAFE)],
        ids=["order-number", "account-number"],
    )
    def test_rejects_unsafe_segments_before_any_request(
        self, order_number: str, account: str | None
    ) -> None:
        client, broker = _refusing_client()

        with pytest.raises(ValueError, match=_INVALID):
            client.orders.get(_PORTFOLIO, order_number, account_number=account)
        assert broker.requests == []


class TestGetByInternalId:
    def test_gets_the_bare_order_by_its_int_id(self) -> None:
        client, broker = _serving(
            "GET", f"{_V1}/orders/byid/{_INTERNAL_ID}", _order_json()
        )

        result = client.orders.get_by_internal_id(_PORTFOLIO, _INTERNAL_ID)

        request = _only(broker)
        assert request.method == "GET"
        assert request.url.path == f"{_V1}/orders/byid/{_INTERNAL_ID}"
        assert isinstance(result, Order)

    @pytest.mark.parametrize("portfolio_id", [_UNSAFE, ""], ids=["unsafe", "empty"])
    def test_rejects_a_bad_portfolio_id_before_any_request(
        self, portfolio_id: str
    ) -> None:
        client, broker = _refusing_client()

        with pytest.raises(ValueError, match=_INVALID):
            client.orders.get_by_internal_id(portfolio_id, _INTERNAL_ID)
        assert broker.requests == []


class TestCalculate:
    def test_posts_the_aliased_request_without_unset_fields(self) -> None:
        client, broker = _serving(
            "POST", f"{_V1}/orders/calculate/basic", {"orderData": _calc_order_data()}
        )

        result = client.orders.calculate(_PORTFOLIO, _basic_order_request())

        request = _only(broker)
        assert request.method == "POST"
        assert request.url.path == f"{_V1}/orders/calculate/basic"
        assert json_of(request) == {
            "direction": "BUY",
            "isin": "US67066G1040",
            "exchange": "NAD",
            "model": "MARKET",
            "units": 10.0,
        }
        assert isinstance(result, CalculationResponse)

    def test_rejects_an_unsafe_portfolio_id_before_any_request(self) -> None:
        client, broker = _refusing_client()

        with pytest.raises(ValueError, match=_INVALID):
            client.orders.calculate(_UNSAFE, _basic_order_request())
        assert broker.requests == []


class TestCalculateRealtime:
    def test_posts_the_aliased_realtime_request(self) -> None:
        client, broker = _serving(
            "POST",
            f"{_V1}/orders/calculate/realtime",
            {"orderData": _realtime_order_data()},
        )

        result = client.orders.calculate_realtime(_PORTFOLIO, _realtime_order_request())

        request = _only(broker)
        assert request.method == "POST"
        assert request.url.path == f"{_V1}/orders/calculate/realtime"
        assert json_of(request) == {
            "direction": "BUY",
            "isin": "US67066G1040",
            "exchange": "NAD",
            "units": 5.0,
        }
        assert isinstance(result, CalculationRealtimeResponse)


class TestPlace:
    def test_posts_the_calculated_order_in_its_envelope(self) -> None:
        client, broker = _serving("POST", f"{_V1}/orders/create/basic", _order_json())
        calculated = CalculatedOrder.model_validate(_calc_order_data())

        result = client.orders.place(_PORTFOLIO, calculated)

        request = _only(broker)
        assert request.method == "POST"
        assert request.url.path == f"{_V1}/orders/create/basic"
        assert json_of(request) == {"orderData": _calc_order_data()}
        assert isinstance(result, Order)

    def test_rejects_an_unsafe_portfolio_id_before_any_request(self) -> None:
        client, broker = _refusing_client()
        calculated = CalculatedOrder.model_validate(_calc_order_data())

        with pytest.raises(ValueError, match=_INVALID):
            client.orders.place(_UNSAFE, calculated)
        assert broker.requests == []


class TestPlaceRealtime:
    @pytest.mark.parametrize(
        ("customer_id", "extra"),
        [(None, {}), ("CUST-1", {"customerId": "CUST-1"})],
        ids=["without-customer-id", "with-customer-id"],
    )
    def test_posts_the_calculated_realtime_order(
        self, customer_id: str | None, extra: JsonObject
    ) -> None:
        client, broker = _serving(
            "POST", f"{_V1}/orders/create/realtime", _order_json()
        )
        calculated = CalculatedRealtimeOrder.model_validate(_realtime_order_data())

        result = client.orders.place_realtime(_PORTFOLIO, calculated, customer_id)

        request = _only(broker)
        assert request.method == "POST"
        assert request.url.path == f"{_V1}/orders/create/realtime"
        assert json_of(request) == {"orderData": _realtime_order_data(), **extra}
        assert isinstance(result, Order)


class TestCancel:
    def test_sends_a_bodyless_delete_and_accepts_an_empty_answer(self) -> None:
        client, broker = _serving("DELETE", f"{_V1}/orders/{_ORDER_NUMBER}", status=204)

        client.orders.cancel(_PORTFOLIO, _ORDER_NUMBER)

        request = _only(broker)
        assert request.method == "DELETE"
        assert request.url.path == f"{_V1}/orders/{_ORDER_NUMBER}"
        assert request.content == b""

    def test_rejects_an_unsafe_order_number_before_any_request(self) -> None:
        client, broker = _refusing_client()

        with pytest.raises(ValueError, match=_INVALID):
            client.orders.cancel(_PORTFOLIO, _UNSAFE)
        assert broker.requests == []
