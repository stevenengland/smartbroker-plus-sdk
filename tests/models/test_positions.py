"""Tests for positions models deserialization."""

import pytest
from pydantic import ValidationError

from smartbroker_plus_api._models._common import AssetQuotation, InstrumentType
from smartbroker_plus_api._models._positions import Position, Positions


def _position_json() -> dict[str, object]:
    return {
        "isin": "US67066G1040",
        "assetName": "Nvidia Corp.",
        "assetShortCode": "NVDA",
        "assetQuotation": "UNIT",
        "instrumentType": "SHARE",
        "custodyCountry": "US",
        "currency": "USD",
        "units": 10.0,
        "purchasePriceTradeCurrency": 120.5,
        "currentPriceTradeCurrency": 135.75,
        "purchaseValue": 1205.0,
        "marketValue": 1357.5,
        "marketValueTradeCurrency": 1357.5,
        "profitLossAbs": 152.5,
        "profitLossAbsTradeCurrency": 152.5,
        "profitLossRel": 0.1266,
    }


def _minimal_position_json() -> dict[str, object]:
    return {
        "isin": "DE0007164600",
        "assetName": "SAP SE",
        "assetQuotation": "UNIT",
        "instrumentType": "SHARE",
        "custodyCountry": "DE",
        "currency": "EUR",
        "units": 5.0,
    }


class TestPosition:
    """Position deserializes vendor JSON and enforces required fields."""

    def test_deserializes_full_response(self) -> None:
        position = Position.model_validate(_position_json())
        assert position.isin == "US67066G1040"
        assert position.asset_name == "Nvidia Corp."
        assert position.asset_short_code == "NVDA"
        assert position.asset_quotation == AssetQuotation.UNIT
        assert position.instrument_type == InstrumentType.SHARE
        assert position.custody_country == "US"
        assert position.currency == "USD"
        assert position.units == _position_json()["units"]
        assert (
            position.purchase_price_trade_currency
            == _position_json()["purchasePriceTradeCurrency"]
        )
        assert (
            position.current_price_trade_currency
            == _position_json()["currentPriceTradeCurrency"]
        )
        assert position.purchase_value == _position_json()["purchaseValue"]
        assert position.market_value == _position_json()["marketValue"]
        assert (
            position.market_value_trade_currency
            == _position_json()["marketValueTradeCurrency"]
        )
        assert position.profit_loss_abs == _position_json()["profitLossAbs"]
        assert (
            position.profit_loss_abs_trade_currency
            == _position_json()["profitLossAbsTradeCurrency"]
        )
        assert position.profit_loss_rel == _position_json()["profitLossRel"]

    def test_required_fields_enforced(self) -> None:
        with pytest.raises(ValidationError):
            Position.model_validate({"isin": "US67066G1040"})

    @pytest.mark.parametrize(
        "attr",
        [
            "asset_short_code",
            "purchase_price_trade_currency",
            "current_price_trade_currency",
            "purchase_value",
            "market_value",
            "market_value_trade_currency",
            "profit_loss_abs",
            "profit_loss_abs_trade_currency",
            "profit_loss_rel",
        ],
    )
    def test_optional_fields_default_to_none(self, attr: str) -> None:
        position = Position.model_validate(_minimal_position_json())
        assert getattr(position, attr) is None

    @pytest.mark.parametrize(
        ("quotation", "expected"),
        [
            ("UNIT", AssetQuotation.UNIT),
            ("PERCENTAGE", AssetQuotation.PERCENTAGE),
            ("BASE_POINT", AssetQuotation.BASE_POINT),
        ],
    )
    def test_asset_quotation_variants(
        self, quotation: str, expected: AssetQuotation
    ) -> None:
        raw = _minimal_position_json()
        raw["assetQuotation"] = quotation
        assert Position.model_validate(raw).asset_quotation == expected

    @pytest.mark.parametrize(
        ("instrument", "expected"),
        [
            ("SHARE", InstrumentType.SHARE),
            ("BOND", InstrumentType.BOND),
            ("CRYPTO", InstrumentType.CRYPTO),
            ("INVESTMENTFUND", InstrumentType.INVESTMENTFUND),
        ],
    )
    def test_instrument_type_variants(
        self, instrument: str, expected: InstrumentType
    ) -> None:
        raw = _minimal_position_json()
        raw["instrumentType"] = instrument
        assert Position.model_validate(raw).instrument_type == expected

    def test_round_trip_serialization(self) -> None:
        position = Position.model_validate(_position_json())
        raw = position.model_dump(by_alias=True)
        restored = Position.model_validate(raw)
        assert restored == position


class TestPositions:
    """Positions wraps a paginated list of Position items."""

    def test_deserializes_paginated_response(self) -> None:
        raw = {
            "items": [_position_json(), _minimal_position_json()],
            "size": 2,
            "total": 50,
        }
        positions = Positions.model_validate(raw)
        assert len(positions.items) == 2
        assert positions.size == 2
        assert positions.total == 50
        assert isinstance(positions.items[0], Position)
        assert isinstance(positions.items[1], Position)

    def test_empty_items(self) -> None:
        positions = Positions.model_validate({"items": [], "size": 0, "total": 0})
        assert positions.items == []
        assert positions.size == 0
        assert positions.total == 0

    def test_required_fields_enforced(self) -> None:
        with pytest.raises(ValidationError):
            Positions.model_validate({"items": []})
