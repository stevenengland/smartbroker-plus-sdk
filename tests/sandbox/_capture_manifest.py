"""Capture manifest for the response-capture script.

Lives outside :mod:`tests.sandbox.capture_responses` so that module
stays under the WPS203 ``too many imported names`` cap when the
manifest carries every concrete descriptor class plus their price-
intent leaves. The script imports :data:`CAPTURE_DESCRIPTORS` and
folds it into its private ``_CAPTURE_DESCRIPTORS`` alias.

Budget-safe ordering:

- Filling models (MARKET, QUOTE) BUY-then-SELL round-trip through
  the manifest so the SELL leg consumes the inventory the BUY just
  created.
- The resting LIMIT BUY (priced below spot) is captured then
  cancelled inline, net-zero.
- The five resting SELL descriptors each self-bracket through
  :func:`tests.sandbox.mutating._bracketing.bracket_resting_sell` —
  a MARKET-BUY acquires the inventory the SELL reserves, the SELL
  is placed, modification-properties read, the SELL cancelled, then
  a closing MARKET-SELL flattens the depot.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Mapping

from ._guards import AboveSpot, BelowSpot, SpotOffset
from ._run_id import resolve_run_id
from .mutating._assets import MERCEDES_BENZ_GETTEX
from .mutating._run_nudge import stamp_descriptor
from .mutating._descriptors import (
    LimitDescriptor,
    MarketDescriptor,
    OcoDescriptor,
    OrderDescriptor,
    QuoteDescriptor,
    StopLimitDescriptor,
    StopLossDescriptor,
    TrailingStopDescriptor,
)

# A capture-manifest entry: ``(model bucket, direction, descriptor)``.
CaptureEntry = tuple[str, str, OrderDescriptor]


CAPTURE_DESCRIPTORS: list[CaptureEntry] = [
    (
        "limit",
        "buy",
        LimitDescriptor(
            name="limit_buy_basic",
            direction="BUY",
            units=1.0,
            asset=MERCEDES_BENZ_GETTEX,
            limit=BelowSpot(pct=Decimal("0.20")),
        ),
    ),
    (
        "market",
        "buy",
        MarketDescriptor(
            name="market_buy_equity",
            direction="BUY",
            units=1.0,
            asset=MERCEDES_BENZ_GETTEX,
        ),
    ),
    (
        "market",
        "sell",
        MarketDescriptor(
            name="market_sell_equity",
            direction="SELL",
            units=1.0,
            asset=MERCEDES_BENZ_GETTEX,
        ),
    ),
    (
        "quote",
        "buy",
        QuoteDescriptor(
            name="quote_buy_equity",
            direction="BUY",
            units=1.0,
            asset=MERCEDES_BENZ_GETTEX,
        ),
    ),
    (
        "quote",
        "sell",
        QuoteDescriptor(
            name="quote_sell_equity",
            direction="SELL",
            units=1.0,
            asset=MERCEDES_BENZ_GETTEX,
        ),
    ),
    # Resting-SELL bracket descriptors: the dispatch routes each
    # through ``bracket_resting_sell``. Price intents are chosen so
    # the resting order queues rather than fills.
    (
        "limit",
        "sell",
        LimitDescriptor(
            name="limit_sell_basic",
            direction="SELL",
            units=1.0,
            asset=MERCEDES_BENZ_GETTEX,
            limit=AboveSpot(pct=Decimal("0.20")),
        ),
    ),
    (
        "stop_loss",
        "sell",
        StopLossDescriptor(
            name="stop_loss_sell_basic",
            direction="SELL",
            units=1.0,
            asset=MERCEDES_BENZ_GETTEX,
            stop_limit=BelowSpot(pct=Decimal("0.20")),
        ),
    ),
    (
        "stop_limit",
        "sell",
        StopLimitDescriptor(
            name="stop_limit_sell_basic",
            direction="SELL",
            units=1.0,
            asset=MERCEDES_BENZ_GETTEX,
            stop_limit=BelowSpot(pct=Decimal("0.20")),
            limit=BelowSpot(pct=Decimal("0.25")),
        ),
    ),
    (
        "oco",
        "sell",
        OcoDescriptor(
            name="oco_sell_basic",
            direction="SELL",
            units=1.0,
            asset=MERCEDES_BENZ_GETTEX,
            limit=AboveSpot(pct=Decimal("0.20")),
            stop_limit=BelowSpot(pct=Decimal("0.20")),
        ),
    ),
    (
        "trailing_stop_loss",
        "sell",
        TrailingStopDescriptor(
            name="trailing_stop_loss_sell_basic",
            direction="SELL",
            units=1.0,
            asset=MERCEDES_BENZ_GETTEX,
            trailing_stop=SpotOffset(pct=Decimal("0.10")),
            stop_limit=BelowSpot(pct=Decimal("0.20")),
        ),
    ),
]


def run_stamped_descriptors(env: Mapping[str, str]) -> list[CaptureEntry]:
    """Return the manifest with this run's discriminator stamped on.

    The capture operator drives the same placement path as the mutating
    tier and meets the same duplicate-order guard, so its payloads have
    to vary per run too. Each entry's corpus slot is its placement site,
    which keeps the ten descriptors distinct from one another as well as
    from the previous run.

    Args:
        env: Environment mapping, read for ``SB_SANDBOX_RUN_ID``. Pin it
            to re-capture a slot with the payload a previous run
            submitted.

    Returns:
        A new list of entries; :data:`CAPTURE_DESCRIPTORS` is unmodified.
    """
    run_id = resolve_run_id(env)
    return [
        (
            model,
            direction,
            stamp_descriptor(descriptor, run_id=run_id, site=f"{model}/{direction}"),
        )
        for model, direction, descriptor in CAPTURE_DESCRIPTORS
    ]
