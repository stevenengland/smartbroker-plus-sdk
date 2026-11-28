"""Tests for ``client.order_modifications``."""

import inspect

import pytest

from smartbroker_plus_sdk import (
    CalculatedModificationValues,
    CalculatedModificationValuesResponse,
    ModificationCalculationRequest,
    ModificationHistory,
    ModificationProperties,
    ModificationRequest,
    ModificationRequestStatus,
    ModificationValues,
)
from smartbroker_plus_sdk import (
    Order,
    OrderModel,
)
from tests._fake_broker import (
    FakeBroker,
)
from tests._public_client import (
    async_wire_client,
    wire_client,
)
from tests._wire_shapes import (
    order_json,
)
from tests.resources._sent import (
    assert_sent_once,
)

_PORTFOLIO = "P-1"
_ORDER_ID = "1234567"
_ORDER_NUMBER = "ORD-001"

_MOD_PROPS_PATH = (
    f"/b2b/api/v1/portfolios/{_PORTFOLIO}/orders/{_ORDER_ID}/modification-properties"
)
_CALC_MOD_PATH = (
    f"/b2b/api/v1/portfolios/{_PORTFOLIO}/orders/{_ORDER_ID}/calculate-modification"
)
_MODIFY_PATH = f"/b2b/api/v1/portfolios/{_PORTFOLIO}/orders/{_ORDER_ID}/modify"
_MOD_HISTORY_PATH = (
    f"/b2b/api/v1/portfolios/{_PORTFOLIO}/orders/{_ORDER_NUMBER}/modification-history"
)


# ---------------------------------------------------------------------------
# JSON builders
# ---------------------------------------------------------------------------


def _order_json() -> dict[str, object]:
    return order_json(
        id=int(_ORDER_ID), number=_ORDER_NUMBER, model="LIMIT", limit=42.5
    )


def _modification_properties_json() -> dict[str, object]:
    return {
        "orderData": _order_json(),
        "currentValues": {
            "model": "LIMIT",
            "limit": 42.5,
            "validityType": "GOOD_FOR_THE_DAY",
        },
        "capabilities": {
            "canChangeModel": True,
            "canChangeLimit": True,
            "canChangeStopLimit": False,
            "canChangeTrailingStop": False,
            "canChangeValidityDateTime": True,
            "allowedOrderModels": ["LIMIT"],
            "allowedValidityTypes": ["GOOD_FOR_THE_DAY", "GOOD_TILL_CANCELLED"],
            "allowedTrailingStopTypes": [],
        },
    }


def _calculated_modification_response_json() -> dict[str, object]:
    return {
        "modificationValues": {
            "model": "LIMIT",
            "limit": 45.0,
            "validityType": "GOOD_FOR_THE_DAY",
            "exanteRequestid": "req-mod-123",
        }
    }


def _modification_history_json() -> dict[str, object]:
    return {
        "orderData": _order_json(),
        "modificationHistory": [
            {
                "id": 99,
                "requestNumber": "REQ-001",
                "createdOn": "2024-01-15T10:30:00Z",
                "modifiedOn": "2024-01-15T10:31:00Z",
                "status": "PROCESSED",
                "model": "LIMIT",
                "limit": 45.0,
                "validityType": "GOOD_FOR_THE_DAY",
            }
        ],
    }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _serving(method: str, path: str, body: dict[str, object]) -> FakeBroker:
    broker = FakeBroker()
    broker.on(method, path, json=body)
    return broker


def _make_modification_request(
    order: Order,
    exante_request_id: str = "req-mod-123",
) -> ModificationRequest:
    calculated = CalculatedModificationValues.model_validate(
        {"model": "LIMIT", "limit": 45.0, "exanteRequestid": exante_request_id}
    )
    modification_values = ModificationValues(model=OrderModel.LIMIT, limit=45.0)
    return ModificationRequest(
        order_data=order,
        calculated=calculated,
        modification_values=modification_values,
    )


# ---------------------------------------------------------------------------
# get_modification_properties (sync)
# ---------------------------------------------------------------------------


class TestGetModificationProperties:
    def test_returns_modification_properties(self) -> None:
        broker = _serving("GET", _MOD_PROPS_PATH, _modification_properties_json())

        result = wire_client(broker).order_modifications.get_modification_properties(
            _PORTFOLIO, _ORDER_ID
        )

        assert_sent_once(broker, "GET", _MOD_PROPS_PATH)
        assert isinstance(result, ModificationProperties)
        assert isinstance(result.order_data, Order)
        assert result.capabilities.can_change_model is True


# ---------------------------------------------------------------------------
# calculate_modification (sync)
# ---------------------------------------------------------------------------


class TestCalculateModification:
    def test_returns_calculated_values(self) -> None:
        broker = _serving(
            "POST", _CALC_MOD_PATH, _calculated_modification_response_json()
        )
        order = Order.model_validate(_order_json())
        request = ModificationCalculationRequest(order_data=order, limit=45.0)

        result = wire_client(broker).order_modifications.calculate_modification(
            _PORTFOLIO, _ORDER_ID, request
        )

        assert_sent_once(
            broker,
            "POST",
            _CALC_MOD_PATH,
            json=request.model_dump(mode="json", by_alias=True, exclude_none=True),
        )
        assert isinstance(result, CalculatedModificationValuesResponse)
        assert result.modification_values.exante_request_id == "req-mod-123"


# ---------------------------------------------------------------------------
# modify_order (sync)
# ---------------------------------------------------------------------------


class TestModifyOrder:
    def test_modifies_order_via_the_bearer_transport(self) -> None:
        broker = _serving("POST", _MODIFY_PATH, _order_json())
        order = Order.model_validate(_order_json())
        request = _make_modification_request(order)

        result = wire_client(broker).order_modifications.modify_order(
            _PORTFOLIO, _ORDER_ID, request
        )

        assert isinstance(result, Order)
        assert result.number == _ORDER_NUMBER


# ---------------------------------------------------------------------------
# get_modification_history (sync)
# ---------------------------------------------------------------------------


class TestGetModificationHistory:
    def test_returns_modification_history(self) -> None:
        broker = _serving("GET", _MOD_HISTORY_PATH, _modification_history_json())

        result = wire_client(broker).order_modifications.get_modification_history(
            _PORTFOLIO, _ORDER_NUMBER
        )

        assert_sent_once(broker, "GET", _MOD_HISTORY_PATH)
        assert isinstance(result, ModificationHistory)
        assert len(result.modification_history) == 1
        assert (
            result.modification_history[0].status == ModificationRequestStatus.PROCESSED
        )


# ---------------------------------------------------------------------------
# Async mirrors
# ---------------------------------------------------------------------------


def _async_modifications() -> object:
    return async_wire_client(FakeBroker()).order_modifications


class TestAsyncOrderModificationsInterface:
    """The async client's modification methods are coroutines (async def)."""

    @pytest.mark.parametrize(
        "method",
        [
            "get_modification_properties",
            "calculate_modification",
            "modify_order",
            "get_modification_history",
        ],
    )
    def test_method_is_coroutine(self, method: str) -> None:
        assert inspect.iscoroutinefunction(getattr(_async_modifications(), method))


class TestAsyncGetModificationProperties:
    @pytest.mark.asyncio
    async def test_returns_modification_properties(self) -> None:
        broker = _serving("GET", _MOD_PROPS_PATH, _modification_properties_json())

        result = await async_wire_client(
            broker
        ).order_modifications.get_modification_properties(_PORTFOLIO, _ORDER_ID)

        assert_sent_once(broker, "GET", _MOD_PROPS_PATH)
        assert isinstance(result, ModificationProperties)
        assert result.capabilities.can_change_model is True


class TestAsyncCalculateModification:
    @pytest.mark.asyncio
    async def test_returns_calculated_values(self) -> None:
        broker = _serving(
            "POST", _CALC_MOD_PATH, _calculated_modification_response_json()
        )
        order = Order.model_validate(_order_json())
        request = ModificationCalculationRequest(order_data=order, limit=45.0)

        result = await async_wire_client(
            broker
        ).order_modifications.calculate_modification(_PORTFOLIO, _ORDER_ID, request)

        assert_sent_once(
            broker,
            "POST",
            _CALC_MOD_PATH,
            json=request.model_dump(mode="json", by_alias=True, exclude_none=True),
        )
        assert isinstance(result, CalculatedModificationValuesResponse)
        assert result.modification_values.exante_request_id == "req-mod-123"


class TestAsyncModifyOrder:
    @pytest.mark.asyncio
    async def test_modifies_order_via_the_bearer_transport(self) -> None:
        broker = _serving("POST", _MODIFY_PATH, _order_json())
        order = Order.model_validate(_order_json())
        request = _make_modification_request(order)

        result = await async_wire_client(broker).order_modifications.modify_order(
            _PORTFOLIO, _ORDER_ID, request
        )

        assert isinstance(result, Order)
        assert result.number == _ORDER_NUMBER


class TestAsyncGetModificationHistory:
    @pytest.mark.asyncio
    async def test_returns_modification_history(self) -> None:
        broker = _serving("GET", _MOD_HISTORY_PATH, _modification_history_json())

        result = await async_wire_client(
            broker
        ).order_modifications.get_modification_history(_PORTFOLIO, _ORDER_NUMBER)

        assert_sent_once(broker, "GET", _MOD_HISTORY_PATH)
        assert isinstance(result, ModificationHistory)
        assert len(result.modification_history) == 1
