"""Declarative price-intent leaf vocabulary for the guard framework.

Each leaf names a single intent shape (``BelowSpot``, ``AboveSpot``,
``SpotOffset``) and accepts exactly one of ``pct`` (a fractional
``Decimal``, e.g. ``Decimal("0.20")`` for 20 %) or ``abs`` (an absolute
``Decimal``). The other argument must be :data:`None`. Validation runs
in ``__post_init__`` and raises :class:`ValueError`.

The leaves are frozen dataclasses with ``slots=True`` to keep instances
cheap and hashable enough for use as dict keys in descriptor caches.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Optional, Union


def _validate_exactly_one(
    pct: Optional[Decimal],
    abs_: Optional[Decimal],
    kind: str,
) -> None:
    """Enforce the "exactly one of pct/abs" rule on a price intent.

    Args:
        pct: Optional fractional ``Decimal`` (e.g. ``Decimal("0.20")``).
        abs_: Optional absolute ``Decimal``.
        kind: Leaf class name, used in the error message.

    Raises:
        ValueError: When both arguments are set or both are ``None``.
    """
    if pct is not None and abs_ is not None:
        raise ValueError(f"{kind}: pct and abs are mutually exclusive")
    if pct is None and abs_ is None:
        raise ValueError(f"{kind}: one of pct or abs must be set")


@dataclass(frozen=True, slots=True)
class BelowSpot:
    """Intent: a price strictly below the discovered spot.

    Args:
        pct: Fractional distance below spot (e.g. ``Decimal("0.20")``
            for 20 % below). Mutually exclusive with ``abs``.
        abs: Absolute distance below spot, in the trade currency.
            Mutually exclusive with ``pct``.
    """

    pct: Optional[Decimal] = None
    abs: Optional[Decimal] = None

    def __post_init__(self) -> None:
        _validate_exactly_one(self.pct, self.abs, "BelowSpot")


@dataclass(frozen=True, slots=True)
class AboveSpot:
    """Intent: a price strictly above the discovered spot.

    Args:
        pct: Fractional distance above spot. Mutually exclusive with
            ``abs``.
        abs: Absolute distance above spot, in the trade currency.
            Mutually exclusive with ``pct``.
    """

    pct: Optional[Decimal] = None
    abs: Optional[Decimal] = None

    def __post_init__(self) -> None:
        _validate_exactly_one(self.pct, self.abs, "AboveSpot")


@dataclass(frozen=True, slots=True)
class SpotOffset:
    """Intent: a directional offset around the spot.

    The resolver derives the sign from the order direction (SELL-side
    subtracts the offset, BUY-side adds it). Use this leaf for stop
    placements whose direction is intrinsic to the order model.

    Args:
        pct: Fractional offset. Mutually exclusive with ``abs``.
        abs: Absolute offset, in the trade currency. Mutually exclusive
            with ``pct``.
    """

    pct: Optional[Decimal] = None
    abs: Optional[Decimal] = None

    def __post_init__(self) -> None:
        _validate_exactly_one(self.pct, self.abs, "SpotOffset")


PriceIntent = Union[BelowSpot, AboveSpot, SpotOffset]
