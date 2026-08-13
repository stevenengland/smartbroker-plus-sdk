"""Realtime spot-discovery primitive for the guard framework.

Both the sync (:func:`resolve_spot`) and async
(:func:`resolve_spot_async`) variants drive ``calculate_realtime`` with
``OrderModel.QUOTE`` to read the live trade-currency price from the
vendor. The primary path covers equity and is intended to cover crypto
too (PRD #320 D2). For crypto ISINs where the vendor rejects QUOTE-calc
at all, the function falls through to ``client.marketstate.get_crypto_prices``
and pulls the bid/ask midpoint instead (PRD #320 D4).

That fallback is reached for crypto ISINs alone because the marketstate
endpoint accepts nothing else — it serves the Baader crypto feed, and a
securities ISIN answers with an unhandled server error. The branch is a
consequence of the vendor's scope, not a convenience chosen because the
primary path happens to cover equity.

A caller-supplied cache (``dict[tuple[str, str], Decimal]``) memoises
the discovered price for the rest of the run; see
``CaptureSession.spot_cache`` in ``tests/sandbox/capture_responses.py``.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any, MutableMapping, Optional

from smartbroker_plus_sdk.exceptions import SmartbrokerApiError
from smartbroker_plus_sdk.trading import (
    OrderDirection,
    OrderModel,
    RealtimeOrderRequest,
)

from ._errors import SpotResolutionError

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
) -> Decimal:
    """Discover the realtime spot price for an instrument (sync).

    Args:
        client: A :class:`~smartbroker_plus_sdk.SmartbrokerClient` (or
            recorder-hooked variant). Only its ``orders.calculate_realtime``
            and ``marketstate.get_crypto_prices`` resources are touched.
        isin: Instrument ISIN.
        exchange: Exchange short code.
        units: Quantity used to size the QUOTE-calc request.
        portfolio_id: Portfolio used to authorise the QUOTE-calc call.
        cache: Optional ``(isin, exchange) -> Decimal`` cache. Consulted
            before any vendor call; populated on success.

    Returns:
        The trade-currency spot price as a :class:`~decimal.Decimal`.

    Raises:
        SpotResolutionError: When the vendor rejects every available
            path (QUOTE-calc and, for crypto, the marketstate fallback).
    """
    key = (isin, exchange)
    if cache is not None and key in cache:
        return cache[key]

    is_crypto = isin.upper().startswith(_CRYPTO_ISIN_PREFIX)
    request = RealtimeOrderRequest(
        direction=OrderDirection.BUY,
        isin=isin,
        exchange=exchange,
        model=OrderModel.QUOTE,
        units=float(units),
    )
    try:
        response = client.orders.calculate_realtime(portfolio_id, request)
    except SmartbrokerApiError as exc:
        if is_crypto:
            spot = _resolve_via_crypto_prices(client, isin, exc)
        else:
            raise SpotResolutionError(
                f"calculate_realtime QUOTE failed for {isin}@{exchange}: {exc}",
            ) from exc
    else:
        spot = Decimal(str(response.order_data.realtime_price))

    if cache is not None:
        cache[key] = spot
    return spot


async def resolve_spot_async(
    client: Any,
    *,
    isin: str,
    exchange: str,
    units: Decimal,
    portfolio_id: str,
    cache: Optional[SpotCache] = None,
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

    Returns:
        The trade-currency spot price as a :class:`~decimal.Decimal`.

    Raises:
        SpotResolutionError: On vendor rejection of all available paths.
    """
    key = (isin, exchange)
    if cache is not None and key in cache:
        return cache[key]

    is_crypto = isin.upper().startswith(_CRYPTO_ISIN_PREFIX)
    request = RealtimeOrderRequest(
        direction=OrderDirection.BUY,
        isin=isin,
        exchange=exchange,
        model=OrderModel.QUOTE,
        units=float(units),
    )
    try:
        response = await client.orders.calculate_realtime(portfolio_id, request)
    except SmartbrokerApiError as exc:
        if is_crypto:
            spot = await _resolve_via_crypto_prices_async(client, isin, exc)
        else:
            raise SpotResolutionError(
                f"calculate_realtime QUOTE failed for {isin}@{exchange}: {exc}",
            ) from exc
    else:
        spot = Decimal(str(response.order_data.realtime_price))

    if cache is not None:
        cache[key] = spot
    return spot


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
