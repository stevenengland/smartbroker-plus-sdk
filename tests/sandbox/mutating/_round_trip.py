"""Budget-safe order helpers for the mutating sandbox tracers.

Filling models (MARKET, QUOTE) settle synchronously on the sandbox
(~2 s, T+0), so a test that merely places one would leave an open depot
position and spend real budget. These helpers keep the tier's net cost
at spread plus fees:

- :func:`poll_until_executed` waits for a placed order to settle.
- :func:`place_market` calculates, places, and registers a MARKET order
  — used both to acquire the inventory a resting SELL reserves and to
  flatten an open position with a closing SELL.
"""

from __future__ import annotations

import time
from typing import Any, Callable, Optional

from smartbroker_plus_sdk import SmartbrokerClient
from smartbroker_plus_sdk.exceptions import InsufficientBalanceError
from ._assets import _AssetRef
from ._cleanup_registry import CleanupRegistry
from ._descriptors import MarketDescriptor

AccountLookup = Callable[[str], Optional[str]]

_POLL_INTERVAL_S = 2.0
_POLL_MAX = 10

# A flatten SELL placed right after the resting SELL's cancel can race
# the reservation release (the released units take a moment to become
# sellable again), and a closing SELL can likewise race the opening
# BUY's settlement. Both surface as a transient InsufficientBalanceError
# that clears within seconds, so retry the calculate+place at the poll
# cadence before giving up. BUY legs on a funded account never raise it.
_PLACE_RETRY_INTERVAL_S = 2.0
_PLACE_RETRY_MAX = 5


def poll_until_executed(
    client: SmartbrokerClient,
    portfolio_id: str,
    order_number: str,
) -> None:
    """Poll a placed order until it reaches the ``EXECUTED`` state.

    MARKET and QUOTE orders settle synchronously on the sandbox. The
    order is polled up to ten times at 2 s spacing (~20 s window).

    Args:
        client: Sandbox client bound to the mutating tier.
        portfolio_id: Mutating-tier portfolio id.
        order_number: The placed order's number.

    Raises:
        AssertionError: The order reached ``CANCELLED``, or never
            settled within the polling window.
    """
    for poll in range(_POLL_MAX):
        order = client.orders.get(portfolio_id, order_number).items[0]
        if order.status == "EXECUTED":
            return
        if order.status == "CANCELLED":
            raise AssertionError(f"order {order_number} cancelled before it filled")
        if poll + 1 < _POLL_MAX:
            time.sleep(_POLL_INTERVAL_S)
    raise AssertionError(f"order {order_number} did not settle within the window")


def _calculate_and_place(
    client: SmartbrokerClient,
    portfolio_id: str,
    payload: Any,
) -> Any:
    """Calculate then place a MARKET order, retrying transient balance rejections.

    A flatten SELL racing the cancel's reservation release — or a
    closing SELL racing the opening BUY's settlement — can be rejected
    with ``InsufficientBalanceError`` that clears within seconds. Retry
    the calculate+place up to ``_PLACE_RETRY_MAX`` times at
    ``_PLACE_RETRY_INTERVAL_S`` spacing; re-raise once the window is
    exhausted.

    Returns:
        The placed :class:`Order`.

    Raises:
        InsufficientBalanceError: When the transient rejection does not
            clear within the retry window.
    """
    for attempt in range(_PLACE_RETRY_MAX):
        try:
            calculated = client.orders.calculate(portfolio_id, payload)
            return client.orders.place(portfolio_id, calculated.order_data)
        except InsufficientBalanceError:
            if attempt + 1 >= _PLACE_RETRY_MAX:
                raise
            time.sleep(_PLACE_RETRY_INTERVAL_S)
    raise AssertionError("unreachable: place retry loop exited without returning")


def place_market(
    client: SmartbrokerClient,
    portfolio_id: str,
    registry: CleanupRegistry,
    *,
    asset: _AssetRef,
    direction: str,
    units: float,
    account_lookup: AccountLookup,
) -> Any:
    """Calculate, place, and register a MARKET order.

    A ``BUY`` leg acquires the inventory a resting-SELL tracer reserves;
    a ``SELL`` leg flattens an open position left by a filled order.

    The order is registered as non-cancellable: a MARKET order settles on
    placement, so teardown recovers it by flattening the position rather
    than by cancelling the order.

    Args:
        client: Sandbox client bound to the mutating tier.
        portfolio_id: Mutating-tier portfolio id.
        registry: Cleanup registry the placed order is registered with.
        asset: The instrument to trade.
        direction: ``"BUY"`` or ``"SELL"``.
        units: Order size.
        account_lookup: Asset-class to account-number resolver, required
            for the crypto vertical.

    Returns:
        The placed :class:`Order`.

    Raises:
        InsufficientBalanceError: When a transient balance rejection
            (e.g. a flatten SELL racing the cancel's reservation
            release) does not clear within the retry window.
    """
    descriptor = MarketDescriptor(
        name=f"{direction.lower()}_{asset.isin}",
        direction=direction,
        units=units,
        asset=asset,
    )
    payload = descriptor.build_order_data(account_lookup=account_lookup)
    order = _calculate_and_place(client, portfolio_id, payload)
    registry.register(
        order_id=str(order.id),
        order_number=str(order.number),
        cancellable=False,
    )
    return order
