"""Tests for marketstate models deserialization."""

from datetime import datetime, timezone
from typing import Type, Union

import pytest

from smartbroker_plus_api._models._marketstate import CloseData, Marketstate, QuoteData

_AnyModel = Union[CloseData, QuoteData, Marketstate]


def _close_data_json() -> dict[str, object]:
    return {
        "value": 1.23,
        "datetime": "2024-04-15T12:00:00Z",
        "isIndicative": True,
    }


def _quote_data_json() -> dict[str, object]:
    return {
        "value": 45678.9,
        "quantity": 0.5,
        "datetime": "2024-04-15T12:00:01Z",
    }


def _marketstate_json() -> dict[str, object]:
    return {
        "isin": "DE000A0KRJS4",
        "sourceId": "src-1",
        "currency": "EUR",
        "quotationType": "REALTIME",
        "quality": "GOOD",
        "bid": _quote_data_json(),
        "ask": _quote_data_json(),
        "bidClose": _close_data_json(),
        "bidPreviousClose": _close_data_json(),
        "askClose": _close_data_json(),
        "askPreviousClose": _close_data_json(),
    }


@pytest.mark.parametrize("model_class", [CloseData, QuoteData, Marketstate])
def test_all_fields_optional(model_class: Type[_AnyModel]) -> None:
    obj = model_class.model_validate({})
    assert all(v is None for v in obj.model_dump().values())


class TestCloseData:
    """CloseData deserializes vendor JSON and treats all fields optional."""

    def test_deserializes_full_response(self) -> None:
        data = CloseData.model_validate(_close_data_json())
        assert data.value == pytest.approx(1.23)
        assert data.datetime == datetime(2024, 4, 15, 12, 0, 0, tzinfo=timezone.utc)
        assert data.is_indicative is True

    def test_round_trip_serialization(self) -> None:
        data = CloseData.model_validate(_close_data_json())
        as_dict = data.model_dump(by_alias=True)
        assert as_dict["isIndicative"] is True
        assert as_dict["value"] == pytest.approx(1.23)


class TestQuoteData:
    """QuoteData deserializes vendor JSON and treats all fields optional."""

    def test_deserializes_full_response(self) -> None:
        data = QuoteData.model_validate(_quote_data_json())
        assert data.value == pytest.approx(45678.9)
        assert data.quantity == pytest.approx(0.5)
        assert data.datetime == datetime(2024, 4, 15, 12, 0, 1, tzinfo=timezone.utc)

    def test_round_trip_serialization(self) -> None:
        data = QuoteData.model_validate(_quote_data_json())
        as_dict = data.model_dump(by_alias=True)
        assert as_dict["value"] == pytest.approx(45678.9)
        assert as_dict["quantity"] == pytest.approx(0.5)


class TestMarketstate:
    """Marketstate deserializes vendor JSON and treats all fields optional."""

    def test_deserializes_full_response(self) -> None:
        data = Marketstate.model_validate(_marketstate_json())
        assert data.isin == "DE000A0KRJS4"
        assert data.source_id == "src-1"
        assert data.currency == "EUR"
        assert data.quotation_type == "REALTIME"
        assert data.quality == "GOOD"
        assert isinstance(data.bid, QuoteData)
        assert isinstance(data.ask, QuoteData)
        assert isinstance(data.bid_close, CloseData)
        assert isinstance(data.bid_previous_close, CloseData)
        assert isinstance(data.ask_close, CloseData)
        assert isinstance(data.ask_previous_close, CloseData)

    def test_partial_response(self) -> None:
        data = Marketstate.model_validate({"isin": "DE000A0KRJS4", "currency": "EUR"})
        assert data.isin == "DE000A0KRJS4"
        assert data.currency == "EUR"
        assert data.bid is None

    def test_round_trip_serialization(self) -> None:
        data = Marketstate.model_validate(_marketstate_json())
        as_dict = data.model_dump(by_alias=True)
        assert as_dict["isin"] == "DE000A0KRJS4"
        assert as_dict["sourceId"] == "src-1"
        assert as_dict["quotationType"] == "REALTIME"
