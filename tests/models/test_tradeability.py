"""Tests for tradeability models deserialization."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from smartbroker_plus_sdk import (
    AssetDetails,
    AssetQuotation,
    Exchange,
    InstrumentType,
    OrderModel,
    RiskHint,
    Tradeability,
    TradeableExchanges,
)
from smartbroker_plus_sdk import TURBOCERTIFICATE_NOT_ALLOWED
from smartbroker_plus_sdk import ValidityType


def _asset_details_json() -> dict[str, object]:
    return {
        "name": "Nvidia Corp.",
        "isin": "US67066G1040",
        "quotation": "UNIT",
        "instrumentType": "SHARE",
        "isPriipNecessary": False,
        "isKidAvailable": True,
    }


def _exchange_json() -> dict[str, object]:
    return {
        "shortCode": "NAD",
        "displayName": "NASDAQ",
        "currencyShortCode": "USD",
        "models": ["MARKET", "LIMIT"],
        "validityTypes": ["GOOD_FOR_THE_DAY", "GOOD_TILL_CANCELLED"],
    }


def _tradeable_exchanges_json() -> dict[str, object]:
    return {
        "authorized": True,
        "tradeable": True,
        "assetDetails": _asset_details_json(),
        "riskHints": [],
        "exchanges": [_exchange_json()],
        "authorizedReasons": [],
        "tradeableReasons": [],
    }


def _tradeability_json() -> dict[str, object]:
    return {
        "tradeable": True,
        "buy": _tradeable_exchanges_json(),
        "sell": _tradeable_exchanges_json(),
    }


class TestRiskHint:
    """RiskHint enum matches vendor API values."""

    def test_no_experience_value(self) -> None:
        assert RiskHint.NO_EXPERIENCE == "NO_EXPERIENCE"

    def test_grey_target_market_value(self) -> None:
        assert RiskHint.GREY_TARGET_MARKET == "GREY_TARGET_MARKET"

    def test_negative_target_market_value(self) -> None:
        assert RiskHint.NEGATIVE_TARGET_MARKET == "NEGATIVE_TARGET_MARKET"

    def test_rejects_unknown_value(self) -> None:
        with pytest.raises(ValueError):
            RiskHint("UNKNOWN")


class TestAssetDetails:
    """AssetDetails deserializes vendor JSON and enforces required fields."""

    def test_deserializes_full_response(self) -> None:
        details = AssetDetails.model_validate(_asset_details_json())
        assert details.name == "Nvidia Corp."
        assert details.isin == "US67066G1040"
        assert details.quotation == AssetQuotation.UNIT
        assert details.instrument_type == InstrumentType.SHARE
        assert details.is_priip_necessary is False
        assert details.is_kid_available is True

    def test_required_fields_enforced(self) -> None:
        with pytest.raises(ValidationError):
            AssetDetails.model_validate({"name": "Test"})

    def test_crypto_instrument_type(self) -> None:
        raw = _asset_details_json()
        raw["instrumentType"] = "CRYPTO"
        details = AssetDetails.model_validate(raw)
        assert details.instrument_type == InstrumentType.CRYPTO

    def test_percentage_quotation(self) -> None:
        raw = _asset_details_json()
        raw["quotation"] = "PERCENTAGE"
        details = AssetDetails.model_validate(raw)
        assert details.quotation == AssetQuotation.PERCENTAGE

    def test_round_trip_serialization(self) -> None:
        details = AssetDetails.model_validate(_asset_details_json())
        raw = details.model_dump(by_alias=True)
        restored = AssetDetails.model_validate(raw)
        assert restored == details

    def test_turbo_certificate_true(self) -> None:
        raw = _asset_details_json()
        raw["isTurboCertificate"] = True
        details = AssetDetails.model_validate(raw)
        assert details.is_turbo_certificate is True

    def test_turbo_certificate_false(self) -> None:
        raw = _asset_details_json()
        raw["isTurboCertificate"] = False
        details = AssetDetails.model_validate(raw)
        assert details.is_turbo_certificate is False

    def test_turbo_certificate_absent_is_none(self) -> None:
        details = AssetDetails.model_validate(_asset_details_json())
        assert details.is_turbo_certificate is None


class TestExchange:
    """Exchange deserializes vendor JSON with camelCase aliases."""

    def test_deserializes_full_response(self) -> None:
        exchange = Exchange.model_validate(_exchange_json())
        assert exchange.short_code == "NAD"
        assert exchange.display_name == "NASDAQ"
        assert exchange.currency_short_code == "USD"
        assert exchange.models == [OrderModel.MARKET, OrderModel.LIMIT]
        assert exchange.validity_types == [
            ValidityType.GOOD_FOR_THE_DAY,
            ValidityType.GOOD_TILL_CANCELLED,
        ]

    def test_optional_fields_default_to_none(self) -> None:
        exchange = Exchange.model_validate({})
        assert exchange.short_code is None
        assert exchange.display_name is None
        assert exchange.currency_short_code is None

    def test_empty_lists_default(self) -> None:
        exchange = Exchange.model_validate({})
        assert exchange.models == []
        assert exchange.validity_types == []

    def test_all_order_models(self) -> None:
        raw = _exchange_json()
        raw["models"] = [
            "MARKET",
            "LIMIT",
            "STOP_MARKET",
            "STOP_LIMIT",
            "TRAILING_STOP_LOSS",
            "ONE_CANCELS_THE_OTHER",
        ]
        exchange = Exchange.model_validate(raw)
        assert len(exchange.models) == 6
        assert OrderModel.TRAILING_STOP_LOSS in exchange.models


class TestTradeableExchanges:
    """TradeableExchanges deserializes buy/sell side data."""

    def test_deserializes_full_response(self) -> None:
        te = TradeableExchanges.model_validate(_tradeable_exchanges_json())
        assert te.authorized is True
        assert te.tradeable is True
        assert isinstance(te.asset_details, AssetDetails)
        assert te.asset_details.name == "Nvidia Corp."
        assert len(te.exchanges) == 1
        assert isinstance(te.exchanges[0], Exchange)

    def test_optional_fields_default_to_none(self) -> None:
        te = TradeableExchanges.model_validate({})
        assert te.authorized is None
        assert te.tradeable is None
        assert te.asset_details is None

    def test_empty_lists_default(self) -> None:
        te = TradeableExchanges.model_validate({})
        assert te.risk_hints == []
        assert te.exchanges == []
        assert te.authorized_reasons == []
        assert te.tradeable_reasons == []

    def test_risk_hints_deserialized(self) -> None:
        raw = _tradeable_exchanges_json()
        raw["riskHints"] = ["NO_EXPERIENCE", "GREY_TARGET_MARKET"]
        te = TradeableExchanges.model_validate(raw)
        assert RiskHint.NO_EXPERIENCE in te.risk_hints
        assert RiskHint.GREY_TARGET_MARKET in te.risk_hints

    def test_not_authorized(self) -> None:
        raw = _tradeable_exchanges_json()
        raw["authorized"] = False
        raw["authorizedReasons"] = ["KYC_INCOMPLETE"]
        te = TradeableExchanges.model_validate(raw)
        assert te.authorized is False
        assert "KYC_INCOMPLETE" in te.authorized_reasons

    def test_turbo_certificate_blocked_when_unauthorized_and_reason_present(
        self,
    ) -> None:
        raw = _tradeable_exchanges_json()
        raw["authorized"] = False
        raw["authorizedReasons"] = [TURBOCERTIFICATE_NOT_ALLOWED]
        te = TradeableExchanges.model_validate(raw)
        assert te.is_turbo_certificate_blocked is True

    def test_turbo_certificate_not_blocked_when_authorized_unknown(self) -> None:
        raw = _tradeable_exchanges_json()
        raw["authorized"] = None
        raw["authorizedReasons"] = [TURBOCERTIFICATE_NOT_ALLOWED]
        te = TradeableExchanges.model_validate(raw)
        assert te.is_turbo_certificate_blocked is False

    def test_turbo_certificate_not_blocked_when_reason_absent(self) -> None:
        raw = _tradeable_exchanges_json()
        raw["authorized"] = False
        raw["authorizedReasons"] = ["KYC_INCOMPLETE"]
        te = TradeableExchanges.model_validate(raw)
        assert te.is_turbo_certificate_blocked is False

    def test_turbo_certificate_not_blocked_when_authorized(self) -> None:
        raw = _tradeable_exchanges_json()
        raw["authorized"] = True
        raw["authorizedReasons"] = [TURBOCERTIFICATE_NOT_ALLOWED]
        te = TradeableExchanges.model_validate(raw)
        assert te.is_turbo_certificate_blocked is False


class TestTurboCertificateNotAllowedConstant:
    """TURBOCERTIFICATE_NOT_ALLOWED is part of the public surface."""

    def test_importable_from_package_top_level(self) -> None:
        from smartbroker_plus_sdk import TURBOCERTIFICATE_NOT_ALLOWED

        assert TURBOCERTIFICATE_NOT_ALLOWED == "TURBOCERTIFICATE_NOT_ALLOWED"

    def test_importable_from_market_namespace(self) -> None:
        from smartbroker_plus_sdk.market import TURBOCERTIFICATE_NOT_ALLOWED

        assert TURBOCERTIFICATE_NOT_ALLOWED == "TURBOCERTIFICATE_NOT_ALLOWED"


class TestTradeability:
    """Tradeability is the top-level response model."""

    def test_deserializes_full_response(self) -> None:
        result = Tradeability.model_validate(_tradeability_json())
        assert result.tradeable is True
        assert isinstance(result.buy, TradeableExchanges)
        assert isinstance(result.sell, TradeableExchanges)

    def test_optional_fields_default_to_none(self) -> None:
        result = Tradeability.model_validate({})
        assert result.tradeable is None
        assert result.buy is None
        assert result.sell is None

    def test_not_tradeable(self) -> None:
        result = Tradeability.model_validate({"tradeable": False})
        assert result.tradeable is False

    def test_round_trip_serialization(self) -> None:
        result = Tradeability.model_validate(_tradeability_json())
        raw = result.model_dump(by_alias=True, exclude_none=True)
        restored = Tradeability.model_validate(raw)
        assert restored == result


class TestTradeabilityTurboFromCorpus:
    """The turbo-certificate tradeability surface parses from the committed corpus.

    Network-free guard for ``tradeability/turbo/GET_tradeability_check.json``:
    the captured response for a real turbo-certificate ISIN must keep
    decoding into ``Tradeability`` with ``isTurboCertificate`` surfaced on
    the asset details. The sandbox test account is blocked one gate earlier
    (``FTG_NOT_ACCEPTED``), which preempts the turbo-quiz gate, so the
    ``TURBOCERTIFICATE_NOT_ALLOWED`` authorized-reason never appears in this
    observed response — that combination is a documented Known Absence (see
    the corpus README). The model's ability to surface the turbo reason is
    covered separately by the synthetic unit tests above.
    """

    def _fixture_path(self) -> Path:
        return (
            Path(__file__).resolve().parents[2]
            / "docs"
            / "api_official"
            / "captured_responses"
            / "tradeability"
            / "turbo"
            / "GET_tradeability_check.json"
        )

    def test_decodes_with_turbo_certificate_flag_set(self) -> None:
        payload = json.loads(self._fixture_path().read_text(encoding="utf-8"))

        result = Tradeability.model_validate(payload)

        assert result.buy is not None
        assert result.buy.asset_details is not None
        assert result.buy.asset_details.is_turbo_certificate is True

    def test_authorized_reasons_decode_as_string_list(self) -> None:
        payload = json.loads(self._fixture_path().read_text(encoding="utf-8"))

        result = Tradeability.model_validate(payload)

        assert result.buy is not None
        # The observed block is FTG_NOT_ACCEPTED, which preempts the
        # turbo-quiz gate — TURBOCERTIFICATE_NOT_ALLOWED is a Known Absence.
        assert result.buy.authorized is False
        assert all(isinstance(reason, str) for reason in result.buy.authorized_reasons)
        assert TURBOCERTIFICATE_NOT_ALLOWED not in result.buy.authorized_reasons
