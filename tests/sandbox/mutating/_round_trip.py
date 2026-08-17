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

import logging
import time
from typing import Any, Callable, Optional, Protocol, TypeVar

from smartbroker_plus_sdk import SmartbrokerClient
from smartbroker_plus_sdk.exceptions import (
    InsufficientBalanceError,
    ValidationError,
)
from ._assets import _AssetRef
from ._cleanup_registry import CleanupRegistry
from ._descriptors import MarketDescriptor

AccountLookup = Callable[[str], Optional[str]]

_logger = logging.getLogger("sandbox.mutating")

_Placed = TypeVar("_Placed")

_DUPLICATE_ORDER_TITLE = "Duplicate order"
"""Title the vendor puts on a payload it has already seen.

The response carries no ``messageKey``, so this string is the only
discriminator available. Measured against the sandbox on 2026-08-14.
"""


class FillingDescriptor(Protocol):
    """A descriptor whose order fills on placement, closing leg included.

    Narrower than ``OrderDescriptor``: the closing leg needs only the
    instrument and the size, and reading both from the one descriptor
    instance is what makes the two legs match.
    """

    @property
    def asset(self) -> _AssetRef:
        """The instrument both legs trade."""
        ...

    @property
    def units(self) -> float:
        """Order size, shared by the opening and closing legs."""
        ...


_POLL_INTERVAL_S = 2.0
_POLL_MAX = 10

# A flatten SELL placed right after the resting SELL's cancel can race
# the reservation release (the released units take a moment to become
# sellable again), and a closing SELL can likewise race the opening
# BUY's settlement. Both surface as a transient InsufficientBalanceError
# that clears within seconds, so retry the calculate+place at the poll
# cadence before giving up. BUY legs on a funded account never raise it.
_PLACE_RETRY_INTERVAL_S = 2.0
PLACE_RETRY_MAX = 5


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


def _is_duplicate_order(exc: ValidationError) -> bool:
    """Report whether a 400 is the vendor's duplicate-order guard.

    The guard is keyed on the order's details and fires on ``place``
    only — an identical ``calculate`` is answered normally, so the
    rejection cannot be anticipated before submitting.

    Matching is on the problem detail's title because the response
    carries no ``messageKey`` to map: ``map_message_key_to_exception``
    has nothing to work with and the SDK surfaces the generic
    :class:`ValidationError`. Title text is a weak key — the vendor
    answers in German elsewhere — so this errs towards not matching,
    and a missed match simply costs the retry.
    """
    detail = exc.problem_detail
    return detail is not None and detail.title == _DUPLICATE_ORDER_TITLE


def _is_transient(exc: ValidationError) -> bool:
    """Report whether a rejection clears on its own within seconds."""
    return isinstance(exc, InsufficientBalanceError) or _is_duplicate_order(exc)


def _rejection_name(exc: ValidationError) -> str:
    """Name the guard that fired, for the line that records absorbing it."""
    detail = exc.problem_detail
    return "insufficient balance" if detail is None else str(detail.title)


def _reraise_unless_worth_retrying(exc: ValidationError, attempt: int) -> None:
    """Let a rejection through unless waiting could still clear it."""
    if attempt + 1 >= PLACE_RETRY_MAX or not _is_transient(exc):
        raise exc


def submit_with_retry(
    submit: Callable[[], _Placed],
    *,
    sleep: Optional[Callable[[float], None]] = None,
) -> _Placed:
    """Run a calculate+place, absorbing the vendor's transient rejections.

    Two rejections clear on their own within seconds and mean nothing
    about the order being submitted:

    - ``InsufficientBalanceError`` — a flatten SELL racing the cancel's
      reservation release, or a closing SELL racing the opening BUY's
      settlement.
    - *Duplicate order* — the vendor rejects a payload matching one it
      has already seen. Measured against the sandbox, the guard clears
      in under four seconds, which the retry window covers several
      times over.

    Retrying a placement is safe because both arrive as HTTP 400: the
    order was not accepted, so a resubmission cannot duplicate a fill.

    Args:
        submit: The calculate+place to run. Called once per attempt.
        sleep: Delay function, injected so tests need not wait. Left
            ``None``, :func:`time.sleep` is looked up on each wait
            rather than captured as a default — a default binds the
            function object at import, which silently outruns a test
            that patches the module attribute.

    Returns:
        Whatever ``submit`` returns on its first successful attempt.

    Raises:
        SmartbrokerApiError: The rejection outlasted the retry window,
            or was never one of the two transient guards.
    """
    for attempt in range(PLACE_RETRY_MAX):
        try:
            return submit()
        except ValidationError as exc:
            _reraise_unless_worth_retrying(exc, attempt)
            # INFO, not WARNING: the strict-log guard fails a test on an
            # unconsumed warning, which would turn a rejection this tier
            # exists to absorb into the failure it was meant to prevent.
            # Nothing depends on this line for detection — a title match
            # that stops firing re-raises and fails the test it blocks.
            _logger.info(
                "absorbing a transient rejection (%s), attempt %d of %d",
                _rejection_name(exc),
                attempt + 1,
                PLACE_RETRY_MAX,
            )
        wait = time.sleep if sleep is None else sleep
        wait(_PLACE_RETRY_INTERVAL_S)
    raise AssertionError("unreachable: retry loop exited without returning")


def _calculate_and_place(
    client: SmartbrokerClient,
    portfolio_id: str,
    payload: Any,
) -> Any:
    """Calculate then place a MARKET order, retrying transient rejections.

    Returns:
        The placed :class:`Order`.
    """

    def _submit() -> Any:
        calculated = client.orders.calculate(portfolio_id, payload)
        return client.orders.place(portfolio_id, calculated.order_data)

    return submit_with_retry(_submit)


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

    The order is registered like any other. A MARKET order settles on
    placement while the venue is open, and teardown then recovers it by
    flattening the position; on a closed venue it rests instead, and the
    cancel teardown issues is what keeps it from leaking.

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
    )
    return order


def close_filling_buy(
    client: SmartbrokerClient,
    portfolio_id: str,
    registry: CleanupRegistry,
    descriptor: FillingDescriptor,
    account_lookup: AccountLookup,
    order: Any,
) -> None:
    """Settle a placed filling BUY and flatten the fill with a closing SELL.

    MARKET and QUOTE orders fill synchronously on the sandbox, so each
    BUY is paired with a MARKET SELL of the same size — that pairing is
    what keeps the tier's net cost at spread plus fees. The size comes
    from the descriptor the BUY was built from, discriminator included,
    so the two legs cannot drift apart.

    Args:
        client: Sandbox client bound to the mutating tier.
        portfolio_id: Mutating-tier portfolio id.
        registry: Cleanup registry the closing SELL is registered with.
        descriptor: The descriptor the opening BUY was built from.
        account_lookup: Asset-class to account-number resolver.
        order: The placed opening BUY.
    """
    poll_until_executed(client, portfolio_id, str(order.number))
    place_market(
        client,
        portfolio_id,
        registry,
        asset=descriptor.asset,
        direction="SELL",
        units=descriptor.units,
        account_lookup=account_lookup,
    )
