"""Unit coverage for sandbox mutating-tier order descriptors."""

from __future__ import annotations

import pytest

from smartbroker_plus_sdk.trading import OrderModel, RealtimeOrderRequest
from tests.sandbox.mutating._assets import APPLE_EQUITY, BITCOIN_CRYPTO
from tests.sandbox.mutating._descriptors import (
    MarketDescriptor,
    OrderDescriptor,
    QuoteDescriptor,
)


def test_market_descriptor_build_order_data_equity() -> None:
    desc = MarketDescriptor(
        name="market_buy_equity",
        direction="BUY",
        units=1.0,
        asset=APPLE_EQUITY,
        validity_type="GOOD_FOR_THE_DAY",
    )
    payload = desc.build_order_data(account_lookup=lambda asset_class: None)
    assert payload.isin == "US67066G1040"
    assert payload.exchange == "NAD"
    assert payload.model == "MARKET"
    assert payload.direction == "BUY"
    assert payload.units == pytest.approx(1.0)
    assert payload.validity_type == "GOOD_FOR_THE_DAY"
    assert payload.custody_country is None
    assert payload.account_number is None


def test_market_descriptor_build_order_data_crypto() -> None:
    desc = MarketDescriptor(
        name="market_buy_crypto",
        direction="BUY",
        units=0.001,
        asset=BITCOIN_CRYPTO,
        validity_type="GOOD_FOR_THE_DAY",
    )
    payload = desc.build_order_data(
        account_lookup=lambda asset_class: (
            "CR-1234" if asset_class == "CRYPTO" else None
        ),
    )
    assert payload.isin == "XC000A2YY6Q6"
    assert payload.exchange == "HYPHE"
    assert payload.custody_country == "DE_CRYPTO"
    assert payload.account_number == "CR-1234"


def test_market_descriptor_crypto_requires_account_lookup() -> None:
    desc = MarketDescriptor(
        name="market_buy_crypto",
        direction="BUY",
        units=0.001,
        asset=BITCOIN_CRYPTO,
        validity_type="GOOD_FOR_THE_DAY",
    )
    with pytest.raises((ValueError, TypeError)):
        desc.build_order_data(account_lookup=lambda asset_class: None)


def test_descriptor_protocol_satisfied_by_market_descriptor() -> None:
    desc: OrderDescriptor = MarketDescriptor(
        name="x",
        direction="BUY",
        units=1.0,
        asset=APPLE_EQUITY,
    )
    assert hasattr(desc, "build_order_data") and callable(desc.build_order_data)
    assert desc.name == "x"


def test_quote_descriptor_builds_realtime_request() -> None:
    desc = QuoteDescriptor(
        name="quote_basic",
        direction="BUY",
        units=1.0,
        asset=APPLE_EQUITY,
    )
    payload = desc.build_order_data(account_lookup=lambda _cls: None)
    assert isinstance(payload, RealtimeOrderRequest)
    assert payload.isin == "US67066G1040"
    assert payload.exchange == "NAD"
    assert payload.model == OrderModel.QUOTE
    assert payload.direction == "BUY"
    assert payload.units == pytest.approx(1.0)
