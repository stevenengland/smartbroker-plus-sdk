"""Resolve a :class:`PriceIntent` against a discovered spot.

The resolver takes the spot price plus the order direction and tick
size and returns a tick-rounded :class:`~decimal.Decimal` priced
according to the intent leaf. Returns the rounded ``Decimal`` so the
descriptor boundary can cast to ``float`` at the
:class:`~smartbroker_plus_sdk.trading.OrderRequest` layer (Decimal-
internal, float at the wire — see PRD #320 D5).
"""

from __future__ import annotations

from decimal import ROUND_DOWN, ROUND_UP, Decimal

from smartbroker_plus_sdk.trading import OrderDirection

from tests.sandbox._guards._intents import (
    AboveSpot,
    BelowSpot,
    PriceIntent,
    SpotOffset,
)


def _round_to_tick(value: Decimal, tick: Decimal, *, rounding: str) -> Decimal:
    """Snap ``value`` to the nearest multiple of ``tick``.

    Args:
        value: The unrounded price.
        tick: The exchange tick size.
        rounding: A :mod:`decimal` rounding mode constant.

    Returns:
        ``value`` rounded to the tick grid, preserving ``tick``'s
        decimal exponent so downstream string formatting matches the
        venue's expectation.
    """
    quotient = (value / tick).quantize(Decimal("1"), rounding=rounding)
    return (quotient * tick).quantize(tick)


def resolve_intent(
    intent: PriceIntent,
    *,
    spot: Decimal,
    direction: OrderDirection,
    tick: Decimal,
) -> Decimal:
    """Materialise a price intent against a discovered spot.

    ``BelowSpot`` rounds toward the safe side for the given order
    direction (SELL: round down so the resting limit stays below
    spot; BUY: round down for the same reason). ``AboveSpot`` rounds
    up symmetrically. ``SpotOffset`` adds for BUY-side and subtracts
    for SELL-side, then rounds toward the safe side.

    Args:
        intent: One of :class:`BelowSpot`, :class:`AboveSpot`, or
            :class:`SpotOffset`.
        spot: Discovered spot price, in the trade currency.
        direction: Order direction. Drives the sign for
            :class:`SpotOffset` and the rounding choice.
        tick: Exchange tick size. Must be positive.

    Returns:
        The tick-rounded price.

    Raises:
        ValueError: If ``spot`` is non-positive, ``tick`` is
            non-positive, or ``intent`` is not a recognised leaf.
    """
    if spot <= Decimal("0"):
        raise ValueError("spot must be positive")
    if tick <= Decimal("0"):
        raise ValueError("tick must be positive")

    if isinstance(intent, BelowSpot):
        raw = _below(spot, intent)
        return _round_to_tick(raw, tick, rounding=ROUND_DOWN)
    if isinstance(intent, AboveSpot):
        raw = _above(spot, intent)
        return _round_to_tick(raw, tick, rounding=ROUND_UP)
    if isinstance(intent, SpotOffset):
        offset = _offset_amount(spot, intent)
        if direction == OrderDirection.BUY:
            return _round_to_tick(spot + offset, tick, rounding=ROUND_UP)
        return _round_to_tick(spot - offset, tick, rounding=ROUND_DOWN)
    raise ValueError(f"unknown intent leaf: {intent!r}")


def _below(spot: Decimal, intent: BelowSpot) -> Decimal:
    if intent.pct is not None:
        return spot * (Decimal("1") - intent.pct)
    assert intent.abs is not None
    return spot - intent.abs


def _above(spot: Decimal, intent: AboveSpot) -> Decimal:
    if intent.pct is not None:
        return spot * (Decimal("1") + intent.pct)
    assert intent.abs is not None
    return spot + intent.abs


def _offset_amount(spot: Decimal, intent: SpotOffset) -> Decimal:
    if intent.pct is not None:
        return spot * intent.pct
    assert intent.abs is not None
    return intent.abs
