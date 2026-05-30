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
from typing import Any, Dict, List, Tuple

from smartbroker_plus_sdk._exceptions import NotFoundError
from smartbroker_plus_sdk._models._common import (
    OrderDirectionFilter,
    OrderStateScope,
)
from smartbroker_plus_sdk._resources._orders_requests import OrderListFilters
from tests.sandbox.mutating._assets import _AssetRef
from tests.sandbox.mutating._descriptors import MarketDescriptor

_RegisteredOrder = Tuple[str, str]

# Cancellation propagates asynchronously: the open-orders listing can
# still report a just-cancelled order for a moment after cancel_all.
# Re-list a few times before declaring a leak.
_DRAIN_POLL_INTERVAL_S = 2.0
_DRAIN_POLL_MAX = 5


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

    def register(self, *, order_id: str, order_number: str) -> None:
        """Schedule an order for cancellation, recording both identifiers.

        Args:
            order_id: The order's integer primary key, as a string. Used
                by :meth:`assert_drained` to reconcile against the open-
                orders listing.
            order_number: The order's distinct string identifier. Used by
                :meth:`cancel_all` to address the DELETE endpoint.
        """
        self._orders.append((order_id, order_number))

    def cancel_all(self, client: Any, logger: logging.Logger) -> None:
        """Cancel every registered order by number, tolerating 404."""
        for _order_id, order_number in list(self._orders):
            try:
                client.orders.cancel(self.portfolio_id, order_number)
            except NotFoundError:
                logger.warning(
                    "cleanup_registry: order %s already absent (404)", order_number
                )
            except Exception as exc:
                logger.error(
                    "cleanup_registry: cancel %s failed: %s", order_number, exc
                )

    def assert_drained(self, client: Any, logger: logging.Logger) -> None:
        """Raise ``AssertionError`` if any registered order remains open.

        Leaks are matched on the order **id**: the open-orders listing
        reports an integer ``id``, which is compared as a string against
        the registered ids. Because :meth:`cancel_all`'s cancellations
        propagate asynchronously, the listing can still report a
        just-cancelled order; the check re-lists up to ``_DRAIN_POLL_MAX``
        times at ``_DRAIN_POLL_INTERVAL_S`` spacing and only raises once a
        registered order is still open after that window.
        """
        registered_ids = {order_id for order_id, _number in self._orders}
        leaked: List[Any] = []
        for attempt in range(_DRAIN_POLL_MAX):
            leaked = self._open_registered_orders(client, registered_ids)
            if not leaked:
                return
            if attempt + 1 < _DRAIN_POLL_MAX:
                logger.debug(
                    "cleanup_registry: %d order(s) still open, re-checking",
                    len(leaked),
                )
                time.sleep(_DRAIN_POLL_INTERVAL_S)
        ids = ", ".join(str(order.id) for order in leaked)
        raise AssertionError(f"cleanup_registry: leaked orders not cancelled: {ids}")

    def _open_registered_orders(
        self, client: Any, registered_ids: set[str]
    ) -> List[Any]:
        """Return the open orders whose id is in ``registered_ids``."""
        filters = OrderListFilters(order_direction=OrderDirectionFilter.ALL)
        remaining = client.orders.list(
            self.portfolio_id,
            scope=OrderStateScope.OPEN,
            filters=filters,
        )
        return [
            order
            for order in remaining.items
            if str(getattr(order, "id", None)) in registered_ids
        ]

    def flatten_positions(self, client: Any, logger: logging.Logger) -> None:
        """Flatten any registered depot position still open on teardown.

        A safety net for filling-model tests: the placing test pairs its
        BUY with a closing SELL, but a test that fails in between leaves
        the position open. The live depot is queried once, then a MARKET
        SELL is placed for each registered asset still showing non-zero
        units. Best-effort and idempotent — a position the test already
        closed shows zero units and is skipped. Never gates on
        ``is_cancellable``, which the vendor reports unreliably.
        """
        if not self._positions:
            return
        try:
            depot = client.positions.get_positions(self.portfolio_id)
        except Exception as exc:
            logger.error("cleanup_registry: positions lookup failed: %s", exc)
            return
        held = {position.isin: position.units for position in depot.items}
        for isin, asset in self._positions.items():
            units = held.get(isin)
            if units is not None and units > 0:
                self._flatten_one(client, asset, units, logger)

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
