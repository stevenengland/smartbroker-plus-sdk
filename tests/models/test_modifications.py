"""Tests for order modification models."""

import pytest

from smartbroker_plus_sdk import (
    CalculatedModificationValues,
    CalculatedModificationValuesResponse,
    ModificationCalculationRequest,
    ModificationCapabilities,
    ModificationHistory,
    ModificationHistoryEntry,
    ModificationProperties,
    ModificationRequestStatus,
)
from smartbroker_plus_sdk import ModificationValues, Order, OrderModel, ValidityType

# ---------------------------------------------------------------------------
# JSON builders
# ---------------------------------------------------------------------------


def _order_json() -> dict[str, object]:
    return {
        "id": 1234567,
        "number": "1234567",
        "isin": "DE000A0F5UF5",
        "assetName": "Test AG",
        "assetQuotation": "UNIT",
        "instrumentType": "SHARE",
        "direction": "BUY",
        "exchange": "NAD",
        "units": 10.0,
        "model": "LIMIT",
        "status": "OPEN",
        "validityType": "GOOD_FOR_THE_DAY",
        "isCancellable": True,
        "isModifiable": True,
        "creationDateTime": "2024-01-15T10:00:00Z",
        "tradeCurrency": "EUR",
        "limit": 42.5,
    }


def _modification_values_json() -> dict[str, object]:
    return {
        "model": "LIMIT",
        "limit": 42.5,
        "stopLimit": None,
        "trailingStop": None,
        "trailingStopType": None,
        "validityType": "GOOD_FOR_THE_DAY",
        "validityDateTime": None,
    }


def _capabilities_json() -> dict[str, object]:
    return {
        "canChangeModel": True,
        "canChangeLimit": True,
        "canChangeStopLimit": False,
        "canChangeTrailingStop": False,
        "canChangeValidityDateTime": True,
        "allowedOrderModels": ["LIMIT", "STOP_LIMIT"],
        "allowedValidityTypes": ["GOOD_FOR_THE_DAY", "GOOD_TILL_CANCELLED"],
        "allowedTrailingStopTypes": [],
    }


def _modification_properties_json() -> dict[str, object]:
    return {
        "orderData": _order_json(),
        "currentValues": _modification_values_json(),
        "capabilities": _capabilities_json(),
    }


def _calculated_modification_values_json() -> dict[str, object]:
    return {
        "model": "LIMIT",
        "limit": 45.0,
        "stopLimit": None,
        "trailingStop": None,
        "trailingStopType": None,
        "validityType": "GOOD_FOR_THE_DAY",
        "validityDateTime": None,
        "exanteRequestid": "req-mod-123",
    }


def _calculated_modification_values_response_json() -> dict[str, object]:
    return {"modificationValues": _calculated_modification_values_json()}


def _history_entry_json() -> dict[str, object]:
    return {
        "id": 99,
        "requestNumber": "REQ-001",
        "createdOn": "2024-01-15T10:30:00Z",
        "modifiedOn": "2024-01-15T10:31:00Z",
        "status": "PROCESSED",
        "model": "LIMIT",
        "limit": 43.0,
        "stopLimit": None,
        "trailingStop": None,
        "trailingStopType": None,
        "validityType": "GOOD_FOR_THE_DAY",
        "validityDateTime": None,
    }


def _modification_history_json() -> dict[str, object]:
    return {
        "orderData": _order_json(),
        "modificationHistory": [_history_entry_json()],
    }


# ---------------------------------------------------------------------------
# ModificationValues
# ---------------------------------------------------------------------------


class TestModificationValues:
    def test_deserializes_from_vendor_json(self) -> None:
        data = ModificationValues.model_validate(_modification_values_json())

        assert data.model == OrderModel.LIMIT
        assert data.limit == pytest.approx(42.5)
        assert data.validity_type == ValidityType.GOOD_FOR_THE_DAY

    def test_all_fields_optional(self) -> None:
        data = ModificationValues()

        assert data.model is None
        assert data.limit is None

    def test_deserializes_with_alias_names(self) -> None:
        data = ModificationValues.model_validate({"stopLimit": 50.0})

        assert data.stop_limit == pytest.approx(50.0)

    def test_serializes_with_aliases(self) -> None:
        data = ModificationValues(model=OrderModel.LIMIT, limit=42.5)
        serialized = data.model_dump(by_alias=True, exclude_none=True)

        assert serialized["model"] == "LIMIT"
        assert serialized["limit"] == pytest.approx(42.5)
        assert "stopLimit" not in serialized


# ---------------------------------------------------------------------------
# ModificationCapabilities
# ---------------------------------------------------------------------------


class TestModificationCapabilities:
    def test_deserializes_flags(self) -> None:
        data = ModificationCapabilities.model_validate(_capabilities_json())

        assert data.can_change_model is True
        assert data.can_change_limit is True
        assert data.can_change_stop_limit is False

    def test_deserializes_allowed_order_models(self) -> None:
        data = ModificationCapabilities.model_validate(_capabilities_json())

        assert OrderModel.LIMIT in data.allowed_order_models
        assert OrderModel.STOP_LIMIT in data.allowed_order_models

    def test_deserializes_allowed_validity_types(self) -> None:
        data = ModificationCapabilities.model_validate(_capabilities_json())

        assert ValidityType.GOOD_FOR_THE_DAY in data.allowed_validity_types
        assert ValidityType.GOOD_TILL_CANCELLED in data.allowed_validity_types

    def test_deserializes_empty_trailing_stop_types(self) -> None:
        data = ModificationCapabilities.model_validate(_capabilities_json())

        assert data.allowed_trailing_stop_types == []

    def test_all_fields_optional(self) -> None:
        data = ModificationCapabilities()

        assert data.can_change_model is None
        assert data.allowed_order_models == []


# ---------------------------------------------------------------------------
# ModificationProperties
# ---------------------------------------------------------------------------


class TestModificationProperties:
    def test_deserializes_full_response(self) -> None:
        data = ModificationProperties.model_validate(_modification_properties_json())

        assert isinstance(data.order_data, Order)
        assert data.order_data.number == "1234567"
        assert isinstance(data.current_values, ModificationValues)
        assert data.current_values.limit == pytest.approx(42.5)
        assert isinstance(data.capabilities, ModificationCapabilities)
        assert data.capabilities.can_change_model is True


# ---------------------------------------------------------------------------
# ModificationCalculationRequest
# ---------------------------------------------------------------------------


class TestModificationCalculationRequest:
    def test_serializes_with_order_data(self) -> None:
        order = Order.model_validate(_order_json())
        request = ModificationCalculationRequest(order_data=order, limit=45.0)
        serialized = request.model_dump(by_alias=True, exclude_none=True)

        assert "orderData" in serialized
        assert serialized["limit"] == pytest.approx(45.0)

    def test_serializes_excluding_none(self) -> None:
        order = Order.model_validate(_order_json())
        request = ModificationCalculationRequest(order_data=order)
        serialized = request.model_dump(by_alias=True, exclude_none=True)

        assert "limit" not in serialized
        assert "stopLimit" not in serialized

    def test_serializes_stop_limit_with_alias(self) -> None:
        order = Order.model_validate(_order_json())
        request = ModificationCalculationRequest(order_data=order, stop_limit=50.0)
        serialized = request.model_dump(by_alias=True, exclude_none=True)

        assert serialized["stopLimit"] == pytest.approx(50.0)

    def test_serializes_validity_type_with_alias(self) -> None:
        order = Order.model_validate(_order_json())
        request = ModificationCalculationRequest(
            order_data=order, validity_type=ValidityType.GOOD_TILL_CANCELLED
        )
        serialized = request.model_dump(by_alias=True, exclude_none=True)

        assert serialized["validityType"] == "GOOD_TILL_CANCELLED"

    def test_serializes_undefined_validity_type(self) -> None:
        order = Order.model_validate(_order_json())
        request = ModificationCalculationRequest(
            order_data=order, validity_type=ValidityType.UNDEFINED
        )
        serialized = request.model_dump(by_alias=True, exclude_none=True)

        assert serialized["validityType"] == "UNDEFINED"


# ---------------------------------------------------------------------------
# CalculatedModificationValues
# ---------------------------------------------------------------------------


class TestCalculatedModificationValues:
    def test_deserializes_from_vendor_json(self) -> None:
        data = CalculatedModificationValues.model_validate(
            _calculated_modification_values_json()
        )

        assert data.model == OrderModel.LIMIT
        assert data.limit == pytest.approx(45.0)
        assert data.exante_request_id == "req-mod-123"

    def test_exante_request_id_uses_vendor_alias(self) -> None:
        data = CalculatedModificationValues.model_validate({"exanteRequestid": "xyz"})

        assert data.exante_request_id == "xyz"


# ---------------------------------------------------------------------------
# CalculatedModificationValuesResponse
# ---------------------------------------------------------------------------


class TestCalculatedModificationValuesResponse:
    def test_deserializes_wrapper(self) -> None:
        data = CalculatedModificationValuesResponse.model_validate(
            _calculated_modification_values_response_json()
        )

        assert isinstance(data.modification_values, CalculatedModificationValues)
        assert data.modification_values.exante_request_id == "req-mod-123"


# ---------------------------------------------------------------------------
# ModificationHistoryEntry
# ---------------------------------------------------------------------------


class TestModificationHistoryEntry:
    def test_deserializes_entry(self) -> None:
        data = ModificationHistoryEntry.model_validate(_history_entry_json())

        assert data.id == 99
        assert data.request_number == "REQ-001"
        assert data.status == ModificationRequestStatus.PROCESSED

    def test_deserializes_status_enum_values(self) -> None:
        for status_value in ModificationRequestStatus:
            entry = ModificationHistoryEntry.model_validate(
                {**_history_entry_json(), "status": status_value.value}
            )
            assert entry.status == status_value

    def test_all_modification_fields_optional(self) -> None:
        data = ModificationHistoryEntry.model_validate(
            {"id": 1, "requestNumber": "REQ-1", "status": "PROCESSED"}
        )

        assert data.limit is None
        assert data.stop_limit is None


# ---------------------------------------------------------------------------
# ModificationHistory
# ---------------------------------------------------------------------------


class TestModificationHistory:
    def test_deserializes_full_response(self) -> None:
        data = ModificationHistory.model_validate(_modification_history_json())

        assert isinstance(data.order_data, Order)
        assert data.order_data.number == "1234567"
        assert len(data.modification_history) == 1
        assert isinstance(data.modification_history[0], ModificationHistoryEntry)
        assert (
            data.modification_history[0].status == ModificationRequestStatus.PROCESSED
        )

    def test_empty_history(self) -> None:
        data = ModificationHistory.model_validate(
            {"orderData": _order_json(), "modificationHistory": []}
        )

        assert data.modification_history == []
