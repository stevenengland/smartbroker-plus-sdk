"""Pure-helper tests for the OrderModifications request builders.

No httpx, no mockito — just assertions over descriptors returned by
``build_*_request`` functions.

The modification-properties, calculate-modification, and modify endpoints
address an order by its integer **id**; modification-history addresses it
by the string **number** (issue #362).
"""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

import dataclasses

import pytest

from smartbroker_plus_sdk._resources._order_modifications_requests import (
    calculate_modification_path,
    modification_history_path,
    modification_properties_path,
    modify_order_path,
    serialize_calculation_request,
    serialize_modify_request,
)
from smartbroker_plus_sdk._resources._order_modifications_requests import (
    build_calculate_modification_request,
    build_get_modification_history_request,
    build_get_modification_properties_request,
    build_modify_order_request,
    prepare_calculate_modification,
    prepare_get_modification_history,
    prepare_get_modification_properties,
    prepare_modify_order,
)
from smartbroker_plus_sdk._resources._request import ResourceRequest
from smartbroker_plus_sdk import (
    CalculatedModificationValuesResponse,
    ModificationHistory,
    ModificationProperties,
)
from smartbroker_plus_sdk import (
    CalculatedModificationValues,
    ModificationCalculationRequest,
    ModificationRequest,
    ModificationValues,
    Order,
    OrderModel,
)

_PORTFOLIO = "P-1"
_ORDER_ID = "1234567"
_ORDER_NUMBER = "ORD-001"

_PROPS_PATH = (
    f"/b2b/api/v1/portfolios/{_PORTFOLIO}/orders/{_ORDER_ID}/modification-properties"
)
_CALC_PATH = (
    f"/b2b/api/v1/portfolios/{_PORTFOLIO}/orders/{_ORDER_ID}/calculate-modification"
)
_MODIFY_PATH = f"/b2b/api/v1/portfolios/{_PORTFOLIO}/orders/{_ORDER_ID}/modify"
_HISTORY_PATH = (
    f"/b2b/api/v1/portfolios/{_PORTFOLIO}/orders/{_ORDER_NUMBER}/modification-history"
)

_INVALID_SEGMENT_CASES = (
    ("", ".*invalid characters"),
    ("P/1", ".*invalid characters"),
    ("a b", ".*invalid characters"),
    ("../etc", ".*invalid characters"),
)
_INVALID_SEGMENT_IDS = ("empty", "slash", "space", "traversal")


def _order_json() -> dict[str, object]:
    return {
        "id": 1234567,
        "number": _ORDER_NUMBER,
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


def _make_modification_request(
    exante_request_id: str = "req-mod-123",
) -> ModificationRequest:
    order = Order.model_validate(_order_json())
    calculated = CalculatedModificationValues.model_validate(
        {"model": "LIMIT", "limit": 45.0, "exanteRequestid": exante_request_id}
    )
    return ModificationRequest(
        order_data=order,
        calculated=calculated,
        modification_values=ModificationValues(model=OrderModel.LIMIT, limit=45.0),
    )


# ---------------------------------------------------------------------------
# modification_properties_path
# ---------------------------------------------------------------------------


class TestModificationPropertiesPath:
    def test_builds_expected_path(self) -> None:
        assert modification_properties_path(_PORTFOLIO, _ORDER_ID) == _PROPS_PATH

    @pytest.mark.parametrize(
        ("segment", "match"), _INVALID_SEGMENT_CASES, ids=_INVALID_SEGMENT_IDS
    )
    def test_rejects_invalid_portfolio_id(self, segment: str, match: str) -> None:
        with pytest.raises(ValueError, match=match):
            modification_properties_path(segment, _ORDER_ID)

    @pytest.mark.parametrize(
        ("segment", "match"), _INVALID_SEGMENT_CASES, ids=_INVALID_SEGMENT_IDS
    )
    def test_rejects_invalid_order_id(self, segment: str, match: str) -> None:
        with pytest.raises(ValueError, match=match):
            modification_properties_path(_PORTFOLIO, segment)


# ---------------------------------------------------------------------------
# calculate_modification_path
# ---------------------------------------------------------------------------


class TestCalculateModificationPath:
    def test_builds_expected_path(self) -> None:
        assert calculate_modification_path(_PORTFOLIO, _ORDER_ID) == _CALC_PATH

    @pytest.mark.parametrize(
        ("segment", "match"), _INVALID_SEGMENT_CASES, ids=_INVALID_SEGMENT_IDS
    )
    def test_rejects_invalid_portfolio_id(self, segment: str, match: str) -> None:
        with pytest.raises(ValueError, match=match):
            calculate_modification_path(segment, _ORDER_ID)

    @pytest.mark.parametrize(
        ("segment", "match"), _INVALID_SEGMENT_CASES, ids=_INVALID_SEGMENT_IDS
    )
    def test_rejects_invalid_order_id(self, segment: str, match: str) -> None:
        with pytest.raises(ValueError, match=match):
            calculate_modification_path(_PORTFOLIO, segment)


# ---------------------------------------------------------------------------
# modify_order_path
# ---------------------------------------------------------------------------


class TestModifyOrderPath:
    def test_builds_expected_path(self) -> None:
        assert modify_order_path(_PORTFOLIO, _ORDER_ID) == _MODIFY_PATH

    @pytest.mark.parametrize(
        ("segment", "match"), _INVALID_SEGMENT_CASES, ids=_INVALID_SEGMENT_IDS
    )
    def test_rejects_invalid_portfolio_id(self, segment: str, match: str) -> None:
        with pytest.raises(ValueError, match=match):
            modify_order_path(segment, _ORDER_ID)

    @pytest.mark.parametrize(
        ("segment", "match"), _INVALID_SEGMENT_CASES, ids=_INVALID_SEGMENT_IDS
    )
    def test_rejects_invalid_order_id(self, segment: str, match: str) -> None:
        with pytest.raises(ValueError, match=match):
            modify_order_path(_PORTFOLIO, segment)


# ---------------------------------------------------------------------------
# modification_history_path
# ---------------------------------------------------------------------------


class TestModificationHistoryPath:
    def test_builds_expected_path(self) -> None:
        assert modification_history_path(_PORTFOLIO, _ORDER_NUMBER) == _HISTORY_PATH

    @pytest.mark.parametrize(
        ("segment", "match"), _INVALID_SEGMENT_CASES, ids=_INVALID_SEGMENT_IDS
    )
    def test_rejects_invalid_portfolio_id(self, segment: str, match: str) -> None:
        with pytest.raises(ValueError, match=match):
            modification_history_path(segment, _ORDER_NUMBER)

    @pytest.mark.parametrize(
        ("segment", "match"), _INVALID_SEGMENT_CASES, ids=_INVALID_SEGMENT_IDS
    )
    def test_rejects_invalid_order_number(self, segment: str, match: str) -> None:
        with pytest.raises(ValueError, match=match):
            modification_history_path(_PORTFOLIO, segment)


# ---------------------------------------------------------------------------
# serialize_calculation_request
# ---------------------------------------------------------------------------


class TestSerializeCalculationRequest:
    def test_serializes_with_alias_and_excludes_none(self) -> None:
        order = Order.model_validate(_order_json())
        req = ModificationCalculationRequest(order_data=order, limit=45.0)
        result = serialize_calculation_request(req)
        assert result == req.model_dump(by_alias=True, exclude_none=True)
        assert "limit" in result

    def test_excludes_none_fields(self) -> None:
        order = Order.model_validate(_order_json())
        req = ModificationCalculationRequest(order_data=order)
        result = serialize_calculation_request(req)
        assert "limit" not in result


# ---------------------------------------------------------------------------
# serialize_modify_request
# ---------------------------------------------------------------------------


class TestSerializeModifyRequest:
    def test_serializes_expected_keys(self) -> None:
        req = _make_modification_request()
        result = serialize_modify_request(req)
        assert set(result.keys()) == {
            "orderData",
            "modificationValues",
            "exanteRequestid",
        }

    def test_exante_request_id_value(self) -> None:
        req = _make_modification_request(exante_request_id="req-abc-999")
        result = serialize_modify_request(req)
        assert result["exanteRequestid"] == "req-abc-999"

    def test_raises_on_missing_exante_request_id(self) -> None:
        order = Order.model_validate(_order_json())
        calculated = CalculatedModificationValues.model_validate({})
        req = ModificationRequest(
            order_data=order,
            calculated=calculated,
            modification_values=ModificationValues(model=OrderModel.LIMIT),
        )
        with pytest.raises(ValueError):
            serialize_modify_request(req)

    def test_raises_on_empty_exante_request_id(self) -> None:
        req = _make_modification_request(exante_request_id="")
        with pytest.raises(ValueError):
            serialize_modify_request(req)


# ---------------------------------------------------------------------------
# build_get_modification_properties_request
# ---------------------------------------------------------------------------


class TestBuildGetModificationPropertiesRequest:
    def test_builds_expected_descriptor(self) -> None:
        assert build_get_modification_properties_request(
            _PORTFOLIO, _ORDER_ID
        ) == ResourceRequest(method="GET", path=_PROPS_PATH)

    def test_descriptor_is_frozen(self) -> None:
        req = build_get_modification_properties_request(_PORTFOLIO, _ORDER_ID)
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(req, "method", "POST")

    def test_propagates_path_validation_error(self) -> None:
        with pytest.raises(ValueError):
            build_get_modification_properties_request("P/1", _ORDER_ID)


# ---------------------------------------------------------------------------
# build_calculate_modification_request
# ---------------------------------------------------------------------------


class TestBuildCalculateModificationRequest:
    def test_builds_expected_descriptor(self) -> None:
        order = Order.model_validate(_order_json())
        calc_req = ModificationCalculationRequest(order_data=order, limit=45.0)
        descriptor = build_calculate_modification_request(
            _PORTFOLIO, _ORDER_ID, calc_req
        )
        assert descriptor.method == "POST"
        assert descriptor.path == _CALC_PATH
        assert descriptor.json_body == serialize_calculation_request(calc_req)

    def test_descriptor_is_frozen(self) -> None:
        order = Order.model_validate(_order_json())
        calc_req = ModificationCalculationRequest(order_data=order)
        req = build_calculate_modification_request(_PORTFOLIO, _ORDER_ID, calc_req)
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(req, "method", "GET")

    def test_propagates_path_validation_error(self) -> None:
        order = Order.model_validate(_order_json())
        calc_req = ModificationCalculationRequest(order_data=order)
        with pytest.raises(ValueError):
            build_calculate_modification_request("P/1", _ORDER_ID, calc_req)


# ---------------------------------------------------------------------------
# build_modify_order_request
# ---------------------------------------------------------------------------


class TestBuildModifyOrderRequest:
    def test_builds_expected_descriptor(self) -> None:
        mod_req = _make_modification_request()
        descriptor = build_modify_order_request(_PORTFOLIO, _ORDER_ID, mod_req)
        assert descriptor.method == "POST"
        assert descriptor.path == _MODIFY_PATH
        assert descriptor.json_body == serialize_modify_request(mod_req)

    def test_descriptor_is_frozen(self) -> None:
        mod_req = _make_modification_request()
        req = build_modify_order_request(_PORTFOLIO, _ORDER_ID, mod_req)
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(req, "method", "GET")

    def test_propagates_path_validation_error(self) -> None:
        mod_req = _make_modification_request()
        with pytest.raises(ValueError):
            build_modify_order_request("P/1", _ORDER_ID, mod_req)

    def test_propagates_missing_exante_request_id_error(self) -> None:
        order = Order.model_validate(_order_json())
        calculated = CalculatedModificationValues.model_validate({})
        mod_req = ModificationRequest(
            order_data=order,
            calculated=calculated,
            modification_values=ModificationValues(model=OrderModel.LIMIT),
        )
        with pytest.raises(ValueError):
            build_modify_order_request(_PORTFOLIO, _ORDER_ID, mod_req)


# ---------------------------------------------------------------------------
# build_get_modification_history_request
# ---------------------------------------------------------------------------


class TestBuildGetModificationHistoryRequest:
    def test_builds_expected_descriptor(self) -> None:
        assert build_get_modification_history_request(
            _PORTFOLIO, _ORDER_NUMBER
        ) == ResourceRequest(method="GET", path=_HISTORY_PATH)

    def test_descriptor_is_frozen(self) -> None:
        req = build_get_modification_history_request(_PORTFOLIO, _ORDER_NUMBER)
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(req, "method", "POST")

    def test_propagates_path_validation_error(self) -> None:
        with pytest.raises(ValueError):
            build_get_modification_history_request(_PORTFOLIO, "ORD/001")


# ---------------------------------------------------------------------------
# prepare_* helpers
# ---------------------------------------------------------------------------


class TestPrepareGetModificationProperties:
    def test_returns_request_and_model(self) -> None:
        descriptor, model = prepare_get_modification_properties(_PORTFOLIO, _ORDER_ID)
        assert model is ModificationProperties
        assert descriptor == ResourceRequest(method="GET", path=_PROPS_PATH)


class TestPrepareCalculateModification:
    def test_returns_request_and_model(self) -> None:
        order = Order.model_validate(_order_json())
        calc_req = ModificationCalculationRequest(order_data=order, limit=45.0)
        descriptor, model = prepare_calculate_modification(
            _PORTFOLIO, _ORDER_ID, calc_req
        )
        assert model is CalculatedModificationValuesResponse
        assert descriptor.method == "POST"
        assert descriptor.path == _CALC_PATH
        assert descriptor.json_body == serialize_calculation_request(calc_req)


class TestPrepareModifyOrder:
    def test_returns_request_and_model(self) -> None:
        mod_req = _make_modification_request()
        descriptor, model = prepare_modify_order(_PORTFOLIO, _ORDER_ID, mod_req)
        assert model is Order
        assert descriptor.method == "POST"
        assert descriptor.path == _MODIFY_PATH
        assert descriptor.json_body == serialize_modify_request(mod_req)

    def test_propagates_missing_exante_request_id_error(self) -> None:
        order = Order.model_validate(_order_json())
        calculated = CalculatedModificationValues.model_validate({})
        mod_req = ModificationRequest(
            order_data=order,
            calculated=calculated,
            modification_values=ModificationValues(model=OrderModel.LIMIT),
        )
        with pytest.raises(ValueError):
            prepare_modify_order(_PORTFOLIO, _ORDER_ID, mod_req)


class TestPrepareGetModificationHistory:
    def test_returns_request_and_model(self) -> None:
        descriptor, model = prepare_get_modification_history(_PORTFOLIO, _ORDER_NUMBER)
        assert model is ModificationHistory
        assert descriptor == ResourceRequest(method="GET", path=_HISTORY_PATH)
