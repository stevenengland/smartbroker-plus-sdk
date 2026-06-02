"""Unit coverage for sandbox mutating-tier order descriptors."""

from __future__ import annotations

import pytest

from decimal import Decimal

from smartbroker_plus_sdk.trading import OrderModel, RealtimeOrderRequest
from tests.sandbox._guards import (  # private-import-allow: test-suite-internal helper
    AboveSpot,
    BelowSpot,
    SpotOffset,
)
from tests.sandbox.mutating._assets import (  # private-import-allow: test-suite-internal helper
    BITCOIN_CRYPTO,
    MERCEDES_BENZ_GETTEX,
)
from tests.sandbox.mutating._descriptors import (  # private-import-allow: test-suite-internal helper
    LimitDescriptor,
    MarketDescriptor,
    OcoDescriptor,
    OrderDescriptor,
    QuoteDescriptor,
    StopLimitDescriptor,
    StopLossDescriptor,
    TrailingStopDescriptor,
)


def test_market_descriptor_build_order_data_equity() -> None:
    desc = MarketDescriptor(
        name="market_buy_equity",
        direction="BUY",
        units=1.0,
        asset=MERCEDES_BENZ_GETTEX,
        validity_type="GOOD_FOR_THE_DAY",
    )
    payload = desc.build_order_data(account_lookup=lambda asset_class: None)
    assert payload.isin == "DE0007100000"
    assert payload.exchange == "GETTEX"
    assert payload.model == "MARKET"
    assert payload.direction == "BUY"
    assert payload.units == pytest.approx(1.0)
    assert payload.validity_type == "GOOD_FOR_THE_DAY"
    assert payload.custody_country is None
    assert payload.account_number is None


def test_market_descriptor_equity_sell_carries_custody_country() -> None:
    desc = MarketDescriptor(
        name="market_sell_equity",
        direction="SELL",
        units=1.0,
        asset=MERCEDES_BENZ_GETTEX,
        validity_type="GOOD_FOR_THE_DAY",
    )
    payload = desc.build_order_data(account_lookup=lambda _cls: None)
    assert payload.direction == "SELL"
    assert payload.custody_country == "DE"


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
        asset=MERCEDES_BENZ_GETTEX,
    )
    assert hasattr(desc, "build_order_data") and callable(desc.build_order_data)
    assert desc.name == "x"


def test_limit_descriptor_resolves_intent_via_spot_resolver() -> None:
    desc = LimitDescriptor(
        name="limit_buy_basic",
        direction="SELL",
        units=1.0,
        asset=MERCEDES_BENZ_GETTEX,
        limit=BelowSpot(pct=Decimal("0.20")),
    )
    seen: list[tuple[str, str, Decimal]] = []

    def _resolver(isin: str, exchange: str, units: Decimal) -> Decimal:
        seen.append((isin, exchange, units))
        return Decimal("100")

    payload = desc.build_order_data(
        account_lookup=lambda _cls: None,
        spot_resolver=_resolver,
    )
    assert payload.model == OrderModel.LIMIT
    assert payload.limit == pytest.approx(80.0)
    assert seen == [("DE0007100000", "GETTEX", Decimal("1"))]


def test_limit_descriptor_requires_spot_resolver() -> None:
    desc = LimitDescriptor(
        name="limit_buy_basic",
        direction="SELL",
        units=1.0,
        asset=MERCEDES_BENZ_GETTEX,
        limit=BelowSpot(pct=Decimal("0.20")),
    )
    with pytest.raises(ValueError):
        desc.build_order_data(account_lookup=lambda _cls: None)


def test_stop_loss_descriptor_resolves_intent_via_spot_resolver() -> None:
    desc = StopLossDescriptor(
        name="stop_loss_basic",
        direction="SELL",
        units=1.0,
        asset=MERCEDES_BENZ_GETTEX,
        stop_limit=BelowSpot(pct=Decimal("0.20")),
    )
    seen: list[tuple[str, str, Decimal]] = []

    def _resolver(isin: str, exchange: str, units: Decimal) -> Decimal:
        seen.append((isin, exchange, units))
        return Decimal("100")

    payload = desc.build_order_data(
        account_lookup=lambda _cls: None,
        spot_resolver=_resolver,
    )
    assert payload.model == OrderModel.STOP_MARKET
    assert payload.stop_limit == pytest.approx(80.0)
    assert seen == [("DE0007100000", "GETTEX", Decimal("1"))]


def test_stop_loss_descriptor_requires_spot_resolver() -> None:
    desc = StopLossDescriptor(
        name="stop_loss_basic",
        direction="SELL",
        units=1.0,
        asset=MERCEDES_BENZ_GETTEX,
        stop_limit=BelowSpot(pct=Decimal("0.20")),
    )
    with pytest.raises(ValueError):
        desc.build_order_data(account_lookup=lambda _cls: None)


def test_stop_limit_descriptor_resolves_both_intents_one_spot_call() -> None:
    desc = StopLimitDescriptor(
        name="stop_limit_basic",
        direction="BUY",
        units=1.0,
        asset=MERCEDES_BENZ_GETTEX,
        stop_limit=BelowSpot(pct=Decimal("0.30")),
        limit=BelowSpot(pct=Decimal("0.35")),
    )
    seen: list[tuple[str, str, Decimal]] = []

    def _resolver(isin: str, exchange: str, units: Decimal) -> Decimal:
        seen.append((isin, exchange, units))
        return Decimal("100")

    payload = desc.build_order_data(
        account_lookup=lambda _cls: None,
        spot_resolver=_resolver,
    )
    assert payload.model == OrderModel.STOP_LIMIT
    assert payload.stop_limit == pytest.approx(70.0)
    assert payload.limit == pytest.approx(65.0)
    assert seen == [("DE0007100000", "GETTEX", Decimal("1"))]


def test_stop_limit_descriptor_requires_spot_resolver() -> None:
    desc = StopLimitDescriptor(
        name="stop_limit_basic",
        direction="BUY",
        units=1.0,
        asset=MERCEDES_BENZ_GETTEX,
        stop_limit=BelowSpot(pct=Decimal("0.30")),
        limit=BelowSpot(pct=Decimal("0.35")),
    )
    with pytest.raises(ValueError):
        desc.build_order_data(account_lookup=lambda _cls: None)


def test_oco_descriptor_resolves_two_straddling_intents_one_spot_call() -> None:
    desc = OcoDescriptor(
        name="oco_basic",
        direction="BUY",
        units=1.0,
        asset=MERCEDES_BENZ_GETTEX,
        limit=BelowSpot(pct=Decimal("0.10")),
        stop_limit=AboveSpot(pct=Decimal("0.80")),
    )
    seen: list[tuple[str, str, Decimal]] = []

    def _resolver(isin: str, exchange: str, units: Decimal) -> Decimal:
        seen.append((isin, exchange, units))
        return Decimal("150")

    payload = desc.build_order_data(
        account_lookup=lambda _cls: None,
        spot_resolver=_resolver,
    )
    assert payload.model == OrderModel.ONE_CANCELS_THE_OTHER
    assert payload.limit == pytest.approx(135.0)
    assert payload.stop_limit == pytest.approx(270.0)
    assert seen == [("DE0007100000", "GETTEX", Decimal("1"))]


def test_oco_descriptor_requires_spot_resolver() -> None:
    desc = OcoDescriptor(
        name="oco_basic",
        direction="BUY",
        units=1.0,
        asset=MERCEDES_BENZ_GETTEX,
        limit=BelowSpot(pct=Decimal("0.10")),
        stop_limit=AboveSpot(pct=Decimal("0.80")),
    )
    with pytest.raises(ValueError):
        desc.build_order_data(account_lookup=lambda _cls: None)


def test_trailing_stop_descriptor_resolves_stop_limit_and_passes_abs_distance() -> None:
    desc = TrailingStopDescriptor(
        name="trailing_stop_loss_basic",
        direction="SELL",
        units=1.0,
        asset=MERCEDES_BENZ_GETTEX,
        trailing_stop=SpotOffset(abs=Decimal("10")),
        stop_limit=BelowSpot(pct=Decimal("0.90")),
    )
    seen: list[tuple[str, str, Decimal]] = []

    def _resolver(isin: str, exchange: str, units: Decimal) -> Decimal:
        seen.append((isin, exchange, units))
        return Decimal("150")

    payload = desc.build_order_data(
        account_lookup=lambda _cls: None,
        spot_resolver=_resolver,
    )
    assert payload.model == OrderModel.TRAILING_STOP_LOSS
    assert payload.trailing_stop == pytest.approx(10.0)
    assert payload.trailing_stop_type == "ABSOLUTE"
    assert payload.stop_limit == pytest.approx(15.0)
    assert seen == [("DE0007100000", "GETTEX", Decimal("1"))]


def test_trailing_stop_descriptor_pct_offset_passes_percentage_distance() -> None:
    desc = TrailingStopDescriptor(
        name="trailing_stop_loss_pct",
        direction="SELL",
        units=1.0,
        asset=MERCEDES_BENZ_GETTEX,
        trailing_stop=SpotOffset(pct=Decimal("0.10")),
        stop_limit=BelowSpot(pct=Decimal("0.90")),
    )

    def _resolver(_isin: str, _exchange: str, _units: Decimal) -> Decimal:
        return Decimal("150")

    payload = desc.build_order_data(
        account_lookup=lambda _cls: None,
        spot_resolver=_resolver,
    )
    assert payload.trailing_stop == pytest.approx(10.0)
    assert payload.trailing_stop_type == "PERCENTAGE"


def test_trailing_stop_descriptor_requires_spot_resolver() -> None:
    desc = TrailingStopDescriptor(
        name="trailing_stop_loss_basic",
        direction="SELL",
        units=1.0,
        asset=MERCEDES_BENZ_GETTEX,
        trailing_stop=SpotOffset(abs=Decimal("10")),
        stop_limit=BelowSpot(pct=Decimal("0.90")),
    )
    with pytest.raises(ValueError):
        desc.build_order_data(account_lookup=lambda _cls: None)


def test_limit_descriptor_equity_sell_carries_custody_country() -> None:
    desc = LimitDescriptor(
        name="limit_sell_basic",
        direction="SELL",
        units=1.0,
        asset=MERCEDES_BENZ_GETTEX,
        limit=AboveSpot(pct=Decimal("0.20")),
    )
    payload = desc.build_order_data(
        account_lookup=lambda _cls: None,
        spot_resolver=lambda _i, _e, _u: Decimal("100"),
    )
    assert payload.custody_country == "DE"


def test_stop_loss_descriptor_equity_sell_carries_custody_country() -> None:
    desc = StopLossDescriptor(
        name="stop_loss_basic",
        direction="SELL",
        units=1.0,
        asset=MERCEDES_BENZ_GETTEX,
        stop_limit=BelowSpot(pct=Decimal("0.20")),
    )
    payload = desc.build_order_data(
        account_lookup=lambda _cls: None,
        spot_resolver=lambda _i, _e, _u: Decimal("100"),
    )
    assert payload.custody_country == "DE"


def test_stop_limit_descriptor_equity_sell_carries_custody_country() -> None:
    desc = StopLimitDescriptor(
        name="stop_limit_basic",
        direction="SELL",
        units=1.0,
        asset=MERCEDES_BENZ_GETTEX,
        stop_limit=BelowSpot(pct=Decimal("0.30")),
        limit=BelowSpot(pct=Decimal("0.35")),
    )
    payload = desc.build_order_data(
        account_lookup=lambda _cls: None,
        spot_resolver=lambda _i, _e, _u: Decimal("100"),
    )
    assert payload.custody_country == "DE"


def test_oco_descriptor_equity_sell_carries_custody_country() -> None:
    desc = OcoDescriptor(
        name="oco_basic",
        direction="SELL",
        units=1.0,
        asset=MERCEDES_BENZ_GETTEX,
        limit=AboveSpot(pct=Decimal("0.10")),
        stop_limit=BelowSpot(pct=Decimal("0.30")),
    )
    payload = desc.build_order_data(
        account_lookup=lambda _cls: None,
        spot_resolver=lambda _i, _e, _u: Decimal("100"),
    )
    assert payload.custody_country == "DE"


def test_trailing_stop_descriptor_equity_sell_carries_custody_country() -> None:
    desc = TrailingStopDescriptor(
        name="trailing_stop_loss_basic",
        direction="SELL",
        units=1.0,
        asset=MERCEDES_BENZ_GETTEX,
        trailing_stop=SpotOffset(abs=Decimal("10")),
        stop_limit=BelowSpot(pct=Decimal("0.90")),
    )
    payload = desc.build_order_data(
        account_lookup=lambda _cls: None,
        spot_resolver=lambda _i, _e, _u: Decimal("100"),
    )
    assert payload.custody_country == "DE"


def test_quote_descriptor_builds_realtime_request() -> None:
    desc = QuoteDescriptor(
        name="quote_basic",
        direction="BUY",
        units=1.0,
        asset=MERCEDES_BENZ_GETTEX,
    )
    payload = desc.build_order_data(account_lookup=lambda _cls: None)
    assert isinstance(payload, RealtimeOrderRequest)
    assert payload.isin == "DE0007100000"
    assert payload.exchange == "GETTEX"
    assert payload.model == OrderModel.QUOTE
    assert payload.direction == "BUY"
    assert payload.units == pytest.approx(1.0)
    assert payload.custody_country is None


def test_quote_descriptor_equity_sell_carries_custody_country() -> None:
    desc = QuoteDescriptor(
        name="quote_sell_basic",
        direction="SELL",
        units=1.0,
        asset=MERCEDES_BENZ_GETTEX,
    )
    payload = desc.build_order_data(account_lookup=lambda _cls: None)
    assert isinstance(payload, RealtimeOrderRequest)
    assert payload.direction == "SELL"
    assert payload.custody_country == "DE"
