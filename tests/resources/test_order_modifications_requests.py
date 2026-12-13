"""What each OrderModifications call puts on the wire, and which model it returns.

The modification-properties, calculate-modification, and modify endpoints
address an order by its integer **id**; modification-history addresses it
by the string **number** (issue old#362).
"""

from collections.abc import Callable

import httpx
import pytest

from smartbroker_plus_sdk import (
    CalculatedModificationValues,
    CalculatedModificationValuesResponse,
    ModificationCalculationRequest,
    ModificationHistory,
    ModificationProperties,
    ModificationRequest,
    ModificationValues,
    Order,
)
from smartbroker_plus_sdk import (
    OrderModel,
    SmartbrokerClient,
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
    order_json,
)

_PORTFOLIO = "P-1"
_ORDER_ID = "1234567"
_ORDER_NUMBER = "ORD-001"
_ORDER_PATH = f"/b2b/api/v1/portfolios/{_PORTFOLIO}/orders"

_INVALID_SEGMENTS = pytest.mark.parametrize(
    "segment",
    ["", "P/1", "a b", "../etc"],
    ids=["empty", "slash", "space", "traversal"],
)

Call = Callable[[SmartbrokerClient, str, str], object]


def _order_json() -> JsonObject:
    return order_json(
        id=int(_ORDER_ID), number=_ORDER_NUMBER, model="LIMIT", limit=42.5
    )


def _order_on_the_wire() -> JsonObject:
    """The order as the SDK serialises it back: defaulted lists included."""
    return {**_order_json(), "partialExecutionOrders": []}


def _order() -> Order:
    return Order.model_validate(_order_json())


def _modification_request(exante_request_id: str | None) -> ModificationRequest:
    calculated: JsonObject = {"model": "LIMIT", "limit": 45.0}
    if exante_request_id is not None:
        calculated["exanteRequestid"] = exante_request_id
    return ModificationRequest(
        order_data=_order(),
        calculated=CalculatedModificationValues.model_validate(calculated),
        modification_values=ModificationValues(model=OrderModel.LIMIT, limit=45.0),
    )


def _serving(method: str, path: str, body: JsonObject) -> FakeBroker:
    broker = FakeBroker()
    broker.on(method, f"{_ORDER_PATH}/{path}", json=body)
    return broker


def _only(broker: FakeBroker) -> httpx.Request:
    assert len(broker.requests) == 1
    return broker.requests[0]


def _properties(client: SmartbrokerClient, portfolio_id: str, order_id: str) -> object:
    return client.order_modifications.get_modification_properties(
        portfolio_id, order_id
    )


def _calculate(client: SmartbrokerClient, portfolio_id: str, order_id: str) -> object:
    return client.order_modifications.calculate_modification(
        portfolio_id, order_id, ModificationCalculationRequest(order_data=_order())
    )


def _modify(client: SmartbrokerClient, portfolio_id: str, order_id: str) -> object:
    return client.order_modifications.modify_order(
        portfolio_id, order_id, _modification_request("req-mod-123")
    )


def _history(client: SmartbrokerClient, portfolio_id: str, order_number: str) -> object:
    return client.order_modifications.get_modification_history(
        portfolio_id, order_number
    )


_EVERY_CALL = pytest.mark.parametrize(
    "call",
    [_properties, _calculate, _modify, _history],
    ids=["properties", "calculate", "modify", "history"],
)


class TestGetModificationProperties:
    def test_gets_the_properties_of_the_order_by_id(self) -> None:
        broker = _serving(
            "GET",
            f"{_ORDER_ID}/modification-properties",
            {
                "orderData": _order_json(),
                "currentValues": {"model": "LIMIT", "limit": 42.5},
                "capabilities": {"canChangeLimit": True},
            },
        )
        client = wire_client(broker)

        result = client.order_modifications.get_modification_properties(
            _PORTFOLIO, _ORDER_ID
        )

        request = _only(broker)
        assert request.method == "GET"
        assert request.url.path == f"{_ORDER_PATH}/{_ORDER_ID}/modification-properties"
        assert request.content == b""
        assert isinstance(result, ModificationProperties)


class TestCalculateModification:
    def test_posts_the_aliased_request(self) -> None:
        broker = _serving(
            "POST",
            f"{_ORDER_ID}/calculate-modification",
            {"modificationValues": {"exanteRequestid": "req-1"}},
        )
        client = wire_client(broker)

        result = client.order_modifications.calculate_modification(
            _PORTFOLIO,
            _ORDER_ID,
            ModificationCalculationRequest(order_data=_order(), limit=45.0),
        )

        request = _only(broker)
        assert request.method == "POST"
        assert request.url.path == f"{_ORDER_PATH}/{_ORDER_ID}/calculate-modification"
        assert json_of(request) == {"orderData": _order_on_the_wire(), "limit": 45.0}
        assert isinstance(result, CalculatedModificationValuesResponse)

    def test_omits_unset_fields(self) -> None:
        broker = _serving(
            "POST", f"{_ORDER_ID}/calculate-modification", {"modificationValues": {}}
        )
        client = wire_client(broker)

        _calculate(client, _PORTFOLIO, _ORDER_ID)

        assert json_of(_only(broker)) == {"orderData": _order_on_the_wire()}


class TestModifyOrder:
    def test_posts_order_values_and_the_exante_request_id(self) -> None:
        broker = _serving("POST", f"{_ORDER_ID}/modify", _order_json())
        client = wire_client(broker)

        result = client.order_modifications.modify_order(
            _PORTFOLIO, _ORDER_ID, _modification_request("req-abc-999")
        )

        request = _only(broker)
        assert request.method == "POST"
        assert request.url.path == f"{_ORDER_PATH}/{_ORDER_ID}/modify"
        assert json_of(request) == {
            "orderData": _order_on_the_wire(),
            "modificationValues": {"model": "LIMIT", "limit": 45.0},
            "exanteRequestid": "req-abc-999",
        }
        assert isinstance(result, Order)

    @pytest.mark.parametrize("exante_request_id", [None, ""], ids=["missing", "empty"])
    def test_refuses_without_an_exante_request_id_before_any_request(
        self, exante_request_id: str | None
    ) -> None:
        broker = FakeBroker()
        client = wire_client(broker)

        with pytest.raises(ValueError, match="exanteRequestid is required"):
            client.order_modifications.modify_order(
                _PORTFOLIO, _ORDER_ID, _modification_request(exante_request_id)
            )
        assert broker.requests == []


class TestGetModificationHistory:
    def test_gets_the_history_of_the_order_by_number(self) -> None:
        broker = _serving(
            "GET",
            f"{_ORDER_NUMBER}/modification-history",
            {"orderData": _order_json(), "modificationHistory": []},
        )
        client = wire_client(broker)

        result = client.order_modifications.get_modification_history(
            _PORTFOLIO, _ORDER_NUMBER
        )

        request = _only(broker)
        assert request.method == "GET"
        assert request.url.path == f"{_ORDER_PATH}/{_ORDER_NUMBER}/modification-history"
        assert request.content == b""
        assert isinstance(result, ModificationHistory)


class TestPathSegmentValidation:
    """Every endpoint refuses an unsafe segment before anything is sent."""

    @_EVERY_CALL
    @_INVALID_SEGMENTS
    def test_rejects_an_invalid_portfolio_id(self, call: Call, segment: str) -> None:
        broker = FakeBroker()
        client = wire_client(broker)

        with pytest.raises(ValueError, match="invalid characters"):
            call(client, segment, _ORDER_ID)
        assert broker.requests == []

    @_EVERY_CALL
    @_INVALID_SEGMENTS
    def test_rejects_an_invalid_order_segment(self, call: Call, segment: str) -> None:
        broker = FakeBroker()
        client = wire_client(broker)

        with pytest.raises(ValueError, match="invalid characters"):
            call(client, _PORTFOLIO, segment)
        assert broker.requests == []
