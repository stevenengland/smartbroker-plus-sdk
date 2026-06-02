"""Unit coverage for ``resolve_intent`` arithmetic."""

from __future__ import annotations

from decimal import Decimal

import pytest

from smartbroker_plus_sdk.trading import OrderDirection

from tests.sandbox._guards import (  # private-import-allow: test-suite-internal helper
    AboveSpot,
    BelowSpot,
    SpotOffset,
    resolve_intent,
)


class TestBelowSpot:
    def test_pct_sell_rounds_to_safe_side(self) -> None:
        price = resolve_intent(
            BelowSpot(pct=Decimal("0.20")),
            spot=Decimal("100"),
            direction=OrderDirection.SELL,
            tick=Decimal("0.01"),
        )
        assert price == Decimal("80.00")

    def test_abs_at_uneven_tick_rounds_down(self) -> None:
        price = resolve_intent(
            BelowSpot(abs=Decimal("7.07")),
            spot=Decimal("100"),
            direction=OrderDirection.SELL,
            tick=Decimal("0.05"),
        )
        assert price == Decimal("92.90")

    def test_abs_below_spot(self) -> None:
        price = resolve_intent(
            BelowSpot(abs=Decimal("5")),
            spot=Decimal("100"),
            direction=OrderDirection.SELL,
            tick=Decimal("0.01"),
        )
        assert price == Decimal("95.00")


class TestAboveSpot:
    def test_pct_buy_rounds_up(self) -> None:
        price = resolve_intent(
            AboveSpot(pct=Decimal("0.20")),
            spot=Decimal("100"),
            direction=OrderDirection.BUY,
            tick=Decimal("0.01"),
        )
        assert price == Decimal("120.00")

    def test_abs_at_uneven_tick_rounds_up(self) -> None:
        price = resolve_intent(
            AboveSpot(abs=Decimal("7.07")),
            spot=Decimal("100"),
            direction=OrderDirection.BUY,
            tick=Decimal("0.05"),
        )
        assert price == Decimal("107.10")

    def test_abs_above_spot(self) -> None:
        price = resolve_intent(
            AboveSpot(abs=Decimal("5")),
            spot=Decimal("100"),
            direction=OrderDirection.BUY,
            tick=Decimal("0.01"),
        )
        assert price == Decimal("105.00")


class TestSpotOffset:
    def test_abs_sell_subtracts(self) -> None:
        price = resolve_intent(
            SpotOffset(abs=Decimal("10")),
            spot=Decimal("100"),
            direction=OrderDirection.SELL,
            tick=Decimal("0.01"),
        )
        assert price == Decimal("90.00")

    def test_abs_buy_adds(self) -> None:
        price = resolve_intent(
            SpotOffset(abs=Decimal("10")),
            spot=Decimal("100"),
            direction=OrderDirection.BUY,
            tick=Decimal("0.01"),
        )
        assert price == Decimal("110.00")

    def test_pct_sell_subtracts(self) -> None:
        price = resolve_intent(
            SpotOffset(pct=Decimal("0.05")),
            spot=Decimal("200"),
            direction=OrderDirection.SELL,
            tick=Decimal("0.01"),
        )
        assert price == Decimal("190.00")


class TestGuardrails:
    def test_zero_spot_raises(self) -> None:
        with pytest.raises(ValueError):
            resolve_intent(
                BelowSpot(pct=Decimal("0.20")),
                spot=Decimal("0"),
                direction=OrderDirection.SELL,
                tick=Decimal("0.01"),
            )

    def test_negative_tick_raises(self) -> None:
        with pytest.raises(ValueError):
            resolve_intent(
                BelowSpot(pct=Decimal("0.20")),
                spot=Decimal("100"),
                direction=OrderDirection.SELL,
                tick=Decimal("-0.01"),
            )
