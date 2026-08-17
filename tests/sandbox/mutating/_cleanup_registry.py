"""Session-scoped cleanup registry for the mutating sandbox tier.

The :class:`CleanupRegistry` tracks every order placed during a mutating
run and cancels them on teardown. Each order is recorded with **both**
identifiers it is known by: the integer ``id`` and the string ``number``.
The vendor's DELETE endpoint addresses an order by its **number**, so
cancellation uses the number; the open-orders listing reports an order by
its **id**, so :meth:`assert_drained` reconciles against the id.
Cancellation is idempotent (404 is tolerated) and per-order failures are
logged so they never suppress the original test failure.
"""

from __future__ import annotations

import logging
import time
from collections import defaultdict
from dataclasses import dataclass
from typing import Any, DefaultDict, Dict, List

from smartbroker_plus_sdk import NotFoundError
from smartbroker_plus_sdk import OrderDirectionFilter, OrderStateScope
from smartbroker_plus_sdk import OrderListFilters, Paging
from ._assets import _AssetRef
from ._descriptors import MarketDescriptor


@dataclass(frozen=True)
class _RegisteredOrder:
    """One order the registry is responsible for on teardown.

    Attributes:
        order_id: The order's integer primary key, as a string.
        order_number: The order's distinct string identifier.
    """

    order_id: str
    order_number: str


@dataclass(frozen=True)
class _Holding:
    """A depot position and the part of it open SELL orders reserve.

    Attributes:
        asset: The instrument held.
        held: Units the depot reports.
        reserved: Units already promised to still-open SELL orders.
    """

    asset: _AssetRef
    held: float
    reserved: float

    @property
    def sellable(self) -> float:
        """Units a closing SELL may still ask for."""
        return self.held - self.reserved


# Cancellation propagates asynchronously: the open-orders listing can
# still report a just-cancelled order for a moment after cancel_all.
# Re-list a few times before declaring a leak.
_DRAIN_POLL_INTERVAL_S = 2.0
_DRAIN_POLL_MAX = 5

# The open-orders listing pages, and a tier that leaked in an earlier run
# can carry more open orders than one page holds.
_PAGE_SIZE = 100
_PAGE_MAX = 20


class CleanupRegistry:
    """Tracks registered orders and cancels them by number on teardown."""

    def __init__(self, *, portfolio_id: str) -> None:
        self.portfolio_id = portfolio_id
        self._orders: List[_RegisteredOrder] = []
        self._positions: Dict[str, _AssetRef] = {}

    def register_open_position(self, *, asset: _AssetRef) -> None:
        """Record an asset whose depot position must be flattened on teardown.

        Filling-model tests (MARKET, QUOTE) settle a BUY into a real
        depot position. The placing test pairs it with a closing SELL,
        but a test that fails in between would leak the position; this
        registration lets :meth:`flatten_positions` recover it. Keyed by
        ISIN, so repeated registrations of the same instrument collapse.

        Args:
            asset: The instrument the test acquired a position in.
        """
        self._positions[asset.isin] = asset

    def register(
        self,
        *,
        order_id: str,
        order_number: str,
    ) -> None:
        """Schedule an order for cancellation, recording both identifiers.

        Every placed order is registered the same way, including the
        filling models. A MARKET or QUOTE order that has already settled
        answers the DELETE with "order not found", which
        :meth:`_cancel_one` tolerates; the same order left resting by a
        closed venue is recovered instead of leaked. Distinguishing the
        two up front saved one request and cost that recovery.

        Args:
            order_id: The order's integer primary key, as a string. Used
                by :meth:`assert_drained` to reconcile against the open-
                orders listing.
            order_number: The order's distinct string identifier. Used by
                :meth:`cancel_all` to address the DELETE endpoint.
        """
        self._orders.append(
            _RegisteredOrder(
                order_id=order_id,
                order_number=order_number,
            )
        )

    def cancel_all(self, client: Any, logger: logging.Logger) -> None:
        """Cancel every registered order, tolerating 404."""
        for order in list(self._orders):
            self._cancel_one(client, order.order_number, logger)

    def _cancel_one(
        self, client: Any, order_number: str, logger: logging.Logger
    ) -> None:
        """Cancel one order by number, logging rather than raising."""
        try:
            client.orders.cancel(self.portfolio_id, order_number)
        except NotFoundError:
            logger.warning(
                "cleanup_registry: order %s already absent (404)", order_number
            )
        except Exception as exc:
            logger.error("cleanup_registry: cancel %s failed: %s", order_number, exc)

    def assert_drained(self, client: Any, logger: logging.Logger) -> None:
        """Raise ``AssertionError`` if any registered order remains open.

        Leaks are matched on the order **id**: the open-orders listing
        reports an integer ``id``, which is compared as a string against
        the registered ids. Because :meth:`cancel_all`'s cancellations
        propagate asynchronously, the listing can still report a
        just-cancelled order; the check re-lists up to ``_DRAIN_POLL_MAX``
        times at ``_DRAIN_POLL_INTERVAL_S`` spacing and only raises once a
        registered order is still open after that window.

        Each re-check first re-issues the cancel for the orders still
        listed, addressing them by the ``number`` the listing itself
        reports. A single DELETE that failed — rejected in flight, or
        never attempted because the order was placed after
        :meth:`cancel_all` ran — then costs a retry rather than a leak.
        """
        registered_ids = {order.order_id for order in self._orders}
        leaked: List[Any] = []
        for attempt in range(_DRAIN_POLL_MAX):
            leaked = self._open_registered_orders(client, registered_ids)
            if not leaked:
                return
            if attempt + 1 < _DRAIN_POLL_MAX:
                logger.debug(
                    "cleanup_registry: %d order(s) still open, re-cancelling",
                    len(leaked),
                )
                self._recancel(client, leaked, logger)
                time.sleep(_DRAIN_POLL_INTERVAL_S)
        ids = ", ".join(str(order.id) for order in leaked)
        raise AssertionError(f"cleanup_registry: leaked orders not cancelled: {ids}")

    def _recancel(self, client: Any, leaked: List[Any], logger: logging.Logger) -> None:
        """Re-issue a cancel for each still-open order, by listed number."""
        for order in leaked:
            number = getattr(order, "number", None)
            if number is not None:
                self._cancel_one(client, str(number), logger)

    def _open_registered_orders(
        self, client: Any, registered_ids: set[str]
    ) -> List[Any]:
        """Return the open orders whose id is in ``registered_ids``."""
        return [
            order
            for order in self._open_orders(client)
            if str(getattr(order, "id", None)) in registered_ids
        ]

    def _open_orders(self, client: Any) -> List[Any]:
        """Return every open order in the portfolio, across all pages.

        The listing is paginated, so a single request sees only the first
        page — enough to miss a leaked order entirely once the portfolio
        carries a backlog. Pages are walked until the reported total is
        covered, a page comes back empty, or ``_PAGE_MAX`` is reached.
        """
        collected: List[Any] = []
        for page in range(1, _PAGE_MAX + 1):
            filters = OrderListFilters(
                order_direction=OrderDirectionFilter.ALL,
                paging=Paging(page_offset=page, page_size=_PAGE_SIZE),
            )
            listing = client.orders.list(
                self.portfolio_id,
                scope=OrderStateScope.OPEN,
                filters=filters,
            )
            collected.extend(listing.items)
            if not listing.items or len(collected) >= listing.total:
                break
        return collected

    def flatten_positions(self, client: Any, logger: logging.Logger) -> None:
        """Flatten any registered depot position still open on teardown.

        A safety net for filling-model tests: the placing test pairs its
        BUY with a closing SELL, but a test that fails in between leaves
        the position open. The live depot is queried once, then a MARKET
        SELL is placed for each registered asset still showing units that
        no open SELL already reserves. Best-effort and idempotent — a
        position the test already closed shows zero units and is skipped.
        Never gates on ``is_cancellable``, which the vendor reports
        unreliably.
        """
        if not self._positions:
            return
        try:
            depot = client.positions.get_positions(self.portfolio_id)
            reserved = self._reserved_units(client)
        except Exception as exc:
            logger.error("cleanup_registry: positions lookup failed: %s", exc)
            return
        held = {position.isin: position.units for position in depot.items}
        for isin, asset in self._positions.items():
            held_units = held.get(isin)
            if held_units is not None:
                holding = _Holding(
                    asset=asset, held=held_units, reserved=reserved[isin]
                )
                self._flatten_holding(client, holding, logger)

    def _flatten_holding(
        self, client: Any, holding: _Holding, logger: logging.Logger
    ) -> None:
        """Sell a holding's unreserved units, or record why it cannot be sold."""
        if holding.sellable > 0:
            self._flatten_one(client, holding.asset, holding.sellable, logger)
        elif holding.held > 0:
            logger.warning(
                "cleanup_registry: %s fully reserved by open SELL orders, "
                "nothing to flatten",
                holding.asset.isin,
            )

    def _reserved_units(self, client: Any) -> DefaultDict[str, float]:
        """Sum the depot units each ISIN's still-open SELL orders reserve.

        A resting SELL holds its units against the depot, and the vendor
        rejects a flatten that asks for more than the unreserved
        remainder with "exceeds available units" — rejecting the whole
        order, not just the excess.
        """
        reserved: DefaultDict[str, float] = defaultdict(float)
        for order in self._open_orders(client):
            if order.direction.value == "SELL":
                reserved[order.isin] += order.units
        return reserved

    def _flatten_one(
        self,
        client: Any,
        asset: _AssetRef,
        units: float,
        logger: logging.Logger,
    ) -> None:
        """Place a single closing MARKET SELL, logging any failure."""
        descriptor = MarketDescriptor(
            name=f"flatten_{asset.isin}",
            direction="SELL",
            units=units,
            asset=asset,
        )
        try:
            payload = descriptor.build_order_data(account_lookup=lambda _cls: None)
            calculated = client.orders.calculate(self.portfolio_id, payload)
            client.orders.place(self.portfolio_id, calculated.order_data)
        except Exception as exc:
            logger.error(
                "cleanup_registry: flatten SELL of %s failed: %s", asset.isin, exc
            )
