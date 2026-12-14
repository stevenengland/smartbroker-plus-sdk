"""Realtime spot-discovery primitive for the guard framework.

Both the sync (:func:`resolve_spot`) and async
(:func:`resolve_spot_async`) variants drive ``calculate_realtime`` with
``OrderModel.QUOTE`` to read the live trade-currency price from the
vendor. The primary path covers equity and is intended to cover crypto
too (PRD old#320 D2). For crypto ISINs where the vendor rejects QUOTE-calc
at all, the function falls through to ``client.marketstate.get_crypto_prices``
and pulls the bid/ask midpoint instead (PRD old#320 D4).

That fallback is reached for crypto ISINs alone because the marketstate
endpoint accepts nothing else — it serves the Baader crypto feed, and a
securities ISIN answers with an unhandled server error. The branch is a
consequence of the vendor's scope, not a convenience chosen because the
primary path happens to cover equity.

A second, opt-in fallback covers the closed venue. While the exchange is
shut the vendor refuses QUOTE-calc outright, but the *basic* calculation
still answers and reports the venue's last traded price. Callers that
know the venue is closed — see ``tests/sandbox/_venue.py`` — pass
``allow_last_price=True`` and get that stale price instead of an error.
It stays opt-in rather than automatic because on a trading day a
rejected realtime quote is a real failure, and silently substituting
stale data would hide it.

A caller-supplied cache (``dict[tuple[str, str], Decimal]``) memoises
the discovered price for the rest of the run; see
``CaptureSession.spot_cache`` in ``tests/sandbox/_capture_session.py``.
"""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Any, MutableMapping, Optional

from smartbroker_plus_sdk.exceptions import SmartbrokerApiError
from smartbroker_plus_sdk.trading import (
    OrderDirection,
    OrderModel,
    OrderRequest,
    RealtimeOrderRequest,
    ValidityType,
)

from ._errors import SpotResolutionError

logger = logging.getLogger("sandbox.spot")

SpotCache = MutableMapping[tuple[str, str], Decimal]

_CRYPTO_ISIN_PREFIX = "XC"


def resolve_spot(
    client: Any,
    *,
    isin: str,
    exchange: str,
    units: Decimal,
    portfolio_id: str,
    cache: Optional[SpotCache] = None,
    allow_last_price: bool = False,
) -> Decimal:
    """Discover the realtime spot price for an instrument (sync).

    Args:
        client: A :class:`~smartbroker_plus_sdk.SmartbrokerClient` (or
            recorder-hooked variant). Only its ``orders.calculate_realtime``,
            ``orders.calculate`` and ``marketstate.get_crypto_prices``
            resources are touched.
        isin: Instrument ISIN.
        exchange: Exchange short code.
        units: Quantity used to size the QUOTE-calc request.
        portfolio_id: Portfolio used to authorise the QUOTE-calc call.
        cache: Optional ``(isin, exchange) -> Decimal`` cache. Consulted
            before any vendor call; populated on success.
        allow_last_price: Permit falling back to the basic calculation's
            last price when the realtime quote is rejected. Off by
            default: while the venue is trading a rejection is a real
            failure, and substituting stale data would hide it. Callers
            that know the venue is shut pass ``True``.

    Returns:
        The trade-currency spot price as a :class:`~decimal.Decimal`.

    Raises:
        SpotResolutionError: When the vendor rejects every available
            path (QUOTE-calc and, for crypto, the marketstate fallback).
    """
    key = (isin, exchange)
    if cache is not None and key in cache:
        return cache[key]

    request = _quote_request(isin, exchange, units)
    try:
        response = client.orders.calculate_realtime(portfolio_id, request)
    except SmartbrokerApiError as exc:
        spot = _resolve_fallback(
            client,
            isin=isin,
            exchange=exchange,
            units=units,
            portfolio_id=portfolio_id,
            quote_error=exc,
            allow_last_price=allow_last_price,
        )
    else:
        spot = Decimal(str(response.order_data.realtime_price))

    if cache is not None:
        cache[key] = spot
    return spot


def _quote_request(isin: str, exchange: str, units: Decimal) -> RealtimeOrderRequest:
    """Build the QUOTE-model realtime calculation used to read spot."""
    return RealtimeOrderRequest(
        direction=OrderDirection.BUY,
        isin=isin,
        exchange=exchange,
        model=OrderModel.QUOTE,
        units=float(units),
    )


def _no_fallback_error(
    isin: str, exchange: str, quote_error: SmartbrokerApiError
) -> SpotResolutionError:
    """The error raised when no fallback path is open to this instrument."""
    return SpotResolutionError(
        f"calculate_realtime QUOTE failed for {isin}@{exchange}: {quote_error}",
    )


def _resolve_fallback(
    client: Any,
    *,
    isin: str,
    exchange: str,
    units: Decimal,
    portfolio_id: str,
    quote_error: SmartbrokerApiError,
    allow_last_price: bool,
) -> Decimal:
    """Pick the fallback path for a refused realtime quote (sync).

    Crypto keeps first claim on the marketstate feed, which is the only
    path that serves it. The last-price fallback is offered to
    everything else, but only when the caller opted in.

    Raises:
        SpotResolutionError: When no fallback path applies, or when the
            chosen one also fails.
    """
    if isin.upper().startswith(_CRYPTO_ISIN_PREFIX):
        return _resolve_via_crypto_prices(client, isin, quote_error)
    if allow_last_price:
        return _resolve_via_last_price(
            client, isin, exchange, units, portfolio_id, quote_error
        )
    raise _no_fallback_error(isin, exchange, quote_error) from quote_error


async def _resolve_fallback_async(
    client: Any,
    *,
    isin: str,
    exchange: str,
    units: Decimal,
    portfolio_id: str,
    quote_error: SmartbrokerApiError,
    allow_last_price: bool,
) -> Decimal:
    """Async twin of :func:`_resolve_fallback`."""
    if isin.upper().startswith(_CRYPTO_ISIN_PREFIX):
        return await _resolve_via_crypto_prices_async(client, isin, quote_error)
    if allow_last_price:
        return await _resolve_via_last_price_async(
            client, isin, exchange, units, portfolio_id, quote_error
        )
    raise _no_fallback_error(isin, exchange, quote_error) from quote_error


async def resolve_spot_async(
    client: Any,
    *,
    isin: str,
    exchange: str,
    units: Decimal,
    portfolio_id: str,
    cache: Optional[SpotCache] = None,
    allow_last_price: bool = False,
) -> Decimal:
    """Discover the realtime spot price for an instrument (async twin).

    Mirrors :func:`resolve_spot` against the async client surface. See
    :func:`resolve_spot` for argument semantics.

    Args:
        client: An :class:`~smartbroker_plus_sdk.AsyncSmartbrokerClient`.
        isin: Instrument ISIN.
        exchange: Exchange short code.
        units: Quantity used to size the QUOTE-calc request.
        portfolio_id: Portfolio used to authorise the QUOTE-calc call.
        cache: Optional cache; see :func:`resolve_spot`.
        allow_last_price: Permit the stale last-price fallback; see
            :func:`resolve_spot`.

    Returns:
        The trade-currency spot price as a :class:`~decimal.Decimal`.

    Raises:
        SpotResolutionError: On vendor rejection of all available paths.
    """
    key = (isin, exchange)
    if cache is not None and key in cache:
        return cache[key]

    request = _quote_request(isin, exchange, units)
    try:
        response = await client.orders.calculate_realtime(portfolio_id, request)
    except SmartbrokerApiError as exc:
        spot = await _resolve_fallback_async(
            client,
            isin=isin,
            exchange=exchange,
            units=units,
            portfolio_id=portfolio_id,
            quote_error=exc,
            allow_last_price=allow_last_price,
        )
    else:
        spot = Decimal(str(response.order_data.realtime_price))

    if cache is not None:
        cache[key] = spot
    return spot


def _last_price_request(isin: str, exchange: str, units: Decimal) -> OrderRequest:
    """Build the basic MARKET calculation used to read a last price."""
    return OrderRequest(
        direction=OrderDirection.BUY,
        isin=isin,
        exchange=exchange,
        model=OrderModel.MARKET,
        units=float(units),
        validity_type=ValidityType.GOOD_FOR_THE_DAY,
    )


def _last_price_from(response: Any, isin: str, exchange: str) -> Decimal:
    """Read ``lastPrice`` off a basic calculation, or fail loudly."""
    raw = getattr(response.order_data, "last_price", None)
    if raw is None:
        raise SpotResolutionError(
            f"last-price fallback for {isin}@{exchange} returned no price",
        )
    return Decimal(str(raw))


def _resolve_via_last_price(
    client: Any,
    isin: str,
    exchange: str,
    units: Decimal,
    portfolio_id: str,
    quote_error: SmartbrokerApiError,
) -> Decimal:
    """Fall through to the basic calculation's last price.

    Reached only when the caller opted in via ``allow_last_price``,
    which it does when the venue is known to be shut. The basic
    calculation keeps answering while the realtime one is refused, and
    the price it reports is the venue's last traded price — stale by
    construction, and adequate for pricing an order that is meant to
    rest well away from market rather than to fill.

    Args:
        client: Sync client exposing ``orders.calculate``.
        isin: Instrument ISIN.
        exchange: Exchange short code.
        units: Quantity used to size the calculation.
        portfolio_id: Portfolio used to authorise the call.
        quote_error: The realtime rejection that triggered the fallback;
            re-raised as the cause if the fallback also fails.

    Returns:
        The last traded price as a :class:`~decimal.Decimal`.

    Raises:
        SpotResolutionError: When the basic calculation also fails or
            reports no last price.
    """
    logger.info(
        "spot for %s@%s substituted the basic calculation's last price: %s",
        isin,
        exchange,
        quote_error,
    )
    request = _last_price_request(isin, exchange, units)
    try:
        response = client.orders.calculate(portfolio_id, request)
    except SmartbrokerApiError as fallback_exc:
        raise SpotResolutionError(
            f"last-price fallback failed for {isin}@{exchange}: {fallback_exc}",
        ) from fallback_exc
    try:
        return _last_price_from(response, isin, exchange)
    except SpotResolutionError as missing:
        raise missing from quote_error


async def _resolve_via_last_price_async(
    client: Any,
    isin: str,
    exchange: str,
    units: Decimal,
    portfolio_id: str,
    quote_error: SmartbrokerApiError,
) -> Decimal:
    """Async twin of :func:`_resolve_via_last_price`."""
    logger.info(
        "spot for %s@%s substituted the basic calculation's last price: %s",
        isin,
        exchange,
        quote_error,
    )
    request = _last_price_request(isin, exchange, units)
    try:
        response = await client.orders.calculate(portfolio_id, request)
    except SmartbrokerApiError as fallback_exc:
        raise SpotResolutionError(
            f"last-price fallback failed for {isin}@{exchange}: {fallback_exc}",
        ) from fallback_exc
    try:
        return _last_price_from(response, isin, exchange)
    except SpotResolutionError as missing:
        raise missing from quote_error


def _resolve_via_crypto_prices(
    client: Any,
    isin: str,
    quote_error: SmartbrokerApiError,
) -> Decimal:
    """Fall through to the marketstate crypto-prices endpoint.

    Args:
        client: Sync client exposing ``marketstate.get_crypto_prices``.
        isin: Crypto ISIN.
        quote_error: The QUOTE-calc error that triggered the fallback;
            re-raised as the cause if the fallback also fails.

    Returns:
        The midpoint of the bid/ask quotes (or whichever side the
        vendor returned).

    Raises:
        SpotResolutionError: When the marketstate endpoint also fails
            or returns no usable price.
    """
    try:
        state = client.marketstate.get_crypto_prices(isin)
    except SmartbrokerApiError as fallback_exc:
        raise SpotResolutionError(
            f"crypto fallback failed for {isin}: {fallback_exc}",
        ) from fallback_exc
    price = _midpoint_from_state(state)
    if price is None:
        raise SpotResolutionError(
            f"crypto fallback for {isin} returned no usable price",
        ) from quote_error
    return price


async def _resolve_via_crypto_prices_async(
    client: Any,
    isin: str,
    quote_error: SmartbrokerApiError,
) -> Decimal:
    """Async twin of :func:`_resolve_via_crypto_prices`."""
    try:
        state = await client.marketstate.get_crypto_prices(isin)
    except SmartbrokerApiError as fallback_exc:
        raise SpotResolutionError(
            f"crypto fallback failed for {isin}: {fallback_exc}",
        ) from fallback_exc
    price = _midpoint_from_state(state)
    if price is None:
        raise SpotResolutionError(
            f"crypto fallback for {isin} returned no usable price",
        ) from quote_error
    return price


def _midpoint_from_state(state: Any) -> Optional[Decimal]:
    """Extract a midpoint from a :class:`Marketstate` response.

    Prefers ``(bid + ask) / 2`` when both are present. Falls back to
    whichever side is set, then to the previous close.
    """
    bid = _quote_value(getattr(state, "bid", None))
    ask = _quote_value(getattr(state, "ask", None))
    if bid is not None and ask is not None:
        return (bid + ask) / Decimal("2")
    if bid is not None:
        return bid
    if ask is not None:
        return ask
    close = _close_value(getattr(state, "bid_previous_close", None))
    if close is not None:
        return close
    return _close_value(getattr(state, "ask_previous_close", None))


def _quote_value(quote: Any) -> Optional[Decimal]:
    if quote is None:
        return None
    value = getattr(quote, "value", None)
    return None if value is None else Decimal(str(value))


def _close_value(close: Any) -> Optional[Decimal]:
    if close is None:
        return None
    value = getattr(close, "value", None)
    return None if value is None else Decimal(str(value))
