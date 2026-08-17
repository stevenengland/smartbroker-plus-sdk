"""Venue-state probe: is the exchange trading right now?

The sandbox tiers depend on a trading venue in two distinct ways — a
live quote to price a resting order against, and a fill to settle a
MARKET or QUOTE round trip. Neither is available while the exchange is
shut, and the vendor signals that condition only indirectly: the
realtime calculation is rejected outright, but the *basic* calculation
still answers, and reports the settlement date it would use.

That settlement date is the signal this module reads. On Saturday
2026-08-15 the vendor answered a GETTEX calculation with a ``tradeDate``
of 2026-08-17 — the following Monday — while ``calculate_realtime`` was
refusing with ``Kursabfrage fehlgeschlagen``. A settlement date later
than today therefore means the venue is not trading today, and it means
so on the vendor's own calendar, which covers exchange holidays and
half-days that a locally shipped weekday rule would miss.

The probe **fails open**. Any error, unexpected response shape or
unparseable date resolves to "open", because the two mistakes are not
symmetric: a false "closed" silently skips the whole tier and keeps
skipping it, while a false "open" produces the loud, already-understood
failures a closed venue causes anyway.
"""

from __future__ import annotations

import logging
from datetime import date, datetime
from typing import Any, Optional
from zoneinfo import ZoneInfo

from smartbroker_plus_sdk.trading import (
    OrderDirection,
    OrderModel,
    OrderRequest,
    ValidityType,
)

logger = logging.getLogger("sandbox.venue")

# The instrument and venue the probe reads. Both sandbox tiers already
# trade this pair, so the probe adds no new vendor surface: the readonly
# order-calculation tests and the mutating tier's resting models both
# price against GETTEX.
VENUE_REFERENCE_ISIN = "DE0007100000"
VENUE_REFERENCE_EXCHANGE = "GETTEX"

# The vendor settles on the exchange's own calendar; Frankfurt venues
# (GETTEX among them) keep Berlin time, so "today" is read there rather
# than in whatever zone the test host happens to run in.
_VENUE_TIMEZONE = ZoneInfo("Europe/Berlin")

# ``tradeDate`` arrives as ``YYYYMMDDHHMMSS``; only the date part is read.
_TRADE_DATE_PREFIX_LENGTH = 8
_TRADE_DATE_FORMAT = "%Y%m%d"


def venue_is_open(
    client: Any,
    *,
    portfolio_id: str,
    isin: str,
    exchange: str,
    today: Optional[date] = None,
) -> bool:
    """Report whether the venue is trading, per the vendor's settlement date.

    Args:
        client: A :class:`~smartbroker_plus_sdk.SmartbrokerClient`. Only
            ``orders.calculate`` is touched — the basic endpoint, which
            answers while the venue is shut where the realtime one does
            not.
        portfolio_id: Portfolio used to authorise the calculation.
        isin: Instrument to calculate against.
        exchange: Exchange short code whose state is being read.
        today: Date to compare the settlement date against; defaults to
            today in Europe/Berlin.

    Returns:
        ``True`` when the reported settlement date is today or earlier,
        or when venue state could not be determined at all. ``False``
        only when the vendor reports a settlement date later than today.
    """
    reference = datetime.now(tz=_VENUE_TIMEZONE).date() if today is None else today

    trade_date = _probe_trade_date(client, portfolio_id, isin, exchange)
    if trade_date is None:
        return True

    is_open = trade_date <= reference
    logger.info(
        "venue %s: settlement date %s vs today %s -> %s",
        exchange,
        trade_date.isoformat(),
        reference.isoformat(),
        "open" if is_open else "closed",
    )
    return is_open


def _probe_trade_date(
    client: Any,
    portfolio_id: str,
    isin: str,
    exchange: str,
) -> Optional[date]:
    """Read the settlement date the vendor would use, or ``None``.

    ``None`` is the fail-open signal: it means the probe could not reach
    a usable answer, never that the venue is shut.
    """
    request = OrderRequest(
        direction=OrderDirection.BUY,
        isin=isin,
        exchange=exchange,
        model=OrderModel.MARKET,
        units=1.0,
        validity_type=ValidityType.GOOD_FOR_THE_DAY,
    )
    try:
        response = client.orders.calculate(portfolio_id, request)
        raw = getattr(response.order_data, "trade_date", None)
    except Exception as exc:
        logger.warning("venue probe failed, assuming open: %s", exc)
        return None
    return _parse_trade_date(raw)


def _parse_trade_date(raw: Any) -> Optional[date]:
    """Parse a ``YYYYMMDDHHMMSS`` settlement stamp into a date."""
    if not isinstance(raw, str) or len(raw) < _TRADE_DATE_PREFIX_LENGTH:
        logger.warning("venue probe read no usable trade date, assuming open")
        return None
    try:
        parsed = datetime.strptime(raw[:_TRADE_DATE_PREFIX_LENGTH], _TRADE_DATE_FORMAT)
    except ValueError:
        logger.warning("venue probe could not parse %r, assuming open", raw)
        return None
    return parsed.date()
