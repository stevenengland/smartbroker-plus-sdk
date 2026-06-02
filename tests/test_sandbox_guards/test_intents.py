"""Unit coverage for price-intent dataclass validators."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from decimal import Decimal

import pytest

from tests.sandbox._guards import (  # private-import-allow: test-suite-internal helper
    AboveSpot,
    BelowSpot,
    SpotOffset,
)


class TestBelowSpot:
    def test_pct_only_constructs(self) -> None:
        intent = BelowSpot(pct=Decimal("0.20"))
        assert intent.pct == Decimal("0.20")
        assert intent.abs is None

    def test_abs_only_constructs(self) -> None:
        intent = BelowSpot(abs=Decimal("5"))
        assert intent.abs == Decimal("5")
        assert intent.pct is None

    def test_both_set_raises(self) -> None:
        with pytest.raises(ValueError):
            BelowSpot(pct=Decimal("0.20"), abs=Decimal("5"))

    def test_neither_set_raises(self) -> None:
        with pytest.raises(ValueError):
            BelowSpot()

    def test_frozen(self) -> None:
        intent = BelowSpot(pct=Decimal("0.10"))
        with pytest.raises(FrozenInstanceError):
            setattr(intent, "pct", Decimal("0.30"))


class TestAboveSpot:
    def test_pct_only_constructs(self) -> None:
        intent = AboveSpot(pct=Decimal("0.10"))
        assert intent.pct == Decimal("0.10")
        assert intent.abs is None

    def test_both_set_raises(self) -> None:
        with pytest.raises(ValueError):
            AboveSpot(pct=Decimal("0.10"), abs=Decimal("5"))

    def test_neither_set_raises(self) -> None:
        with pytest.raises(ValueError):
            AboveSpot()


class TestSpotOffset:
    def test_abs_only_constructs(self) -> None:
        intent = SpotOffset(abs=Decimal("10"))
        assert intent.abs == Decimal("10")
        assert intent.pct is None

    def test_both_set_raises(self) -> None:
        with pytest.raises(ValueError):
            SpotOffset(pct=Decimal("0.10"), abs=Decimal("10"))

    def test_neither_set_raises(self) -> None:
        with pytest.raises(ValueError):
            SpotOffset()
