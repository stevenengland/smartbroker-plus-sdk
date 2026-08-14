"""Move a resolved price further from spot without losing the guarantees.

The mutating tier varies its resting prices per run so the vendor's
duplicate-order guard does not see a repeat. Doing that safely is a
guard-framework concern: the offset has to preserve both properties
:func:`~tests.sandbox._guards.resolve_intent` establishes — the price
stays on the safe side of spot, and it stays on the tick grid.

Both follow from moving *away* from spot by a whole number of ticks.
"""

from __future__ import annotations

from decimal import Decimal

from smartbroker_plus_sdk.trading import OrderDirection

from ._intents import AboveSpot, BelowSpot, PriceIntent, SpotOffset


def nudged_price(
    price: Decimal,
    intent: PriceIntent,
    *,
    direction: OrderDirection,
    tick: Decimal,
    ticks: int,
) -> Decimal:
    """Move a resolved price further from spot by whole ticks.

    Args:
        price: The tick-snapped price the intent resolved to.
        intent: The leaf that produced ``price``, read for which way
            away from spot lies.
        direction: The resolved order direction, which decides that
            question for :class:`SpotOffset`.
        tick: The exchange tick size.
        ticks: How many ticks to move. Zero returns ``price`` unchanged.

    Returns:
        The nudged price, still on the tick grid and still on the safe
        side of spot.

    Raises:
        ValueError: If ``intent`` is not a recognised leaf.
    """
    return price + _away_from_spot(intent, direction) * tick * ticks


def _away_from_spot(intent: PriceIntent, direction: OrderDirection) -> Decimal:
    """Return the sign that moves an intent's price further from spot."""
    if isinstance(intent, BelowSpot):
        return Decimal("-1")
    if isinstance(intent, AboveSpot):
        return Decimal("1")
    if isinstance(intent, SpotOffset):
        if direction == OrderDirection.BUY:
            return Decimal("1")
        return Decimal("-1")
    raise ValueError(f"unknown intent leaf: {intent!r}")
