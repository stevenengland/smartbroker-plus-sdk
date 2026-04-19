"""Tests for cost report models deserialization."""

import pytest

from smartbroker_plus_api._models._common import CostReportPositionType, InstrumentType
from smartbroker_plus_api._models._cost_report import (
    CostReport,
    CostReportOrderData,
    CostReportPosition,
)


def _position_json() -> dict[str, object]:
    return {
        "positionType": "SUM_ENTRYCOSTS",
        "amount": "12.50",
        "percentage": "0.50",
    }


def _order_data_json() -> dict[str, object]:
    return {
        "depotNumber": "12345678",
        "accountNumber": "0987654321",
        "quotation": "UNIT",
        "isin": "US67066G1040",
        "exchange": "XETRA",
        "instrumentType": "SHARE",
        "numbers": "10",
        "price": "450.00",
        "tradeCurrency": "EUR",
    }


def _cost_report_json() -> dict[str, object]:
    return {
        "orderData": _order_data_json(),
        "costsData": [_position_json()],
        "costsOnReturnData": [_position_json()],
    }


class TestCostReportPosition:
    """CostReportPosition deserializes vendor JSON correctly."""

    def test_deserializes_full_position(self) -> None:
        position = CostReportPosition.model_validate(_position_json())
        assert position.position_type == CostReportPositionType.SUM_ENTRYCOSTS
        assert position.amount == "12.50"
        assert position.percentage == "0.50"

    def test_all_fields_optional(self) -> None:
        position = CostReportPosition.model_validate({})
        assert position.position_type is None
        assert position.amount is None
        assert position.percentage is None

    def test_position_type_alias(self) -> None:
        position = CostReportPosition.model_validate(
            {"positionType": "SINGLE_POSITION"}
        )
        assert position.position_type == CostReportPositionType.SINGLE_POSITION

    def test_rejects_unknown_position_type(self) -> None:
        from pydantic import ValidationError

        with pytest.raises(ValidationError):
            CostReportPosition.model_validate({"positionType": "UNKNOWN_TYPE"})


class TestCostReportOrderData:
    """CostReportOrderData deserializes vendor JSON correctly."""

    def test_deserializes_full_order_data(self) -> None:
        order_data = CostReportOrderData.model_validate(_order_data_json())
        assert order_data.depot_number == "12345678"
        assert order_data.account_number == "0987654321"
        assert order_data.quotation == "UNIT"
        assert order_data.isin == "US67066G1040"
        assert order_data.exchange == "XETRA"
        assert order_data.instrument_type == InstrumentType.SHARE
        assert order_data.numbers == "10"
        assert order_data.price == "450.00"
        assert order_data.trade_currency == "EUR"

    def test_all_fields_optional(self) -> None:
        order_data = CostReportOrderData.model_validate({})
        assert order_data.depot_number is None
        assert order_data.instrument_type is None

    def test_camel_case_aliases_accepted(self) -> None:
        order_data = CostReportOrderData.model_validate(
            {"depotNumber": "111", "tradeCurrency": "USD"}
        )
        assert order_data.depot_number == "111"
        assert order_data.trade_currency == "USD"

    def test_snake_case_names_accepted(self) -> None:
        order_data = CostReportOrderData.model_validate(
            {"depot_number": "222", "trade_currency": "GBP"}
        )
        assert order_data.depot_number == "222"
        assert order_data.trade_currency == "GBP"


class TestCostReport:
    """CostReport deserializes vendor JSON and handles edge cases."""

    def test_deserializes_full_response(self) -> None:
        report = CostReport.model_validate(_cost_report_json())
        assert report.order_data is not None
        assert report.order_data.isin == "US67066G1040"
        assert len(report.costs_data) == 1
        assert (
            report.costs_data[0].position_type == CostReportPositionType.SUM_ENTRYCOSTS
        )
        assert len(report.costs_on_return_data) == 1

    def test_order_data_optional(self) -> None:
        report = CostReport.model_validate({"costsData": [], "costsOnReturnData": []})
        assert report.order_data is None

    def test_costs_data_defaults_to_empty_list(self) -> None:
        report = CostReport.model_validate({})
        assert report.costs_data == []
        assert report.costs_on_return_data == []

    def test_camel_case_aliases_accepted(self) -> None:
        report = CostReport.model_validate(
            {
                "orderData": None,
                "costsData": [],
                "costsOnReturnData": [],
            }
        )
        assert report.costs_data == []
        assert report.costs_on_return_data == []
