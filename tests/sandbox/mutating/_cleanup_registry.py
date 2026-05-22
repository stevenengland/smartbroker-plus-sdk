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
from typing import Any, List, Tuple

from smartbroker_plus_sdk._exceptions import NotFoundError
from smartbroker_plus_sdk._models._common import (
    OrderDirectionFilter,
    OrderStateScope,
)
from smartbroker_plus_sdk._resources._orders_requests import OrderListFilters

_RegisteredOrder = Tuple[str, str]


class CleanupRegistry:
    """Tracks registered orders and cancels them by number on teardown."""

    def __init__(self, *, portfolio_id: str) -> None:
        self.portfolio_id = portfolio_id
        self._orders: List[_RegisteredOrder] = []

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
        the registered ids.
        """
        filters = OrderListFilters(order_direction=OrderDirectionFilter.ALL)
        remaining = client.orders.list(
            self.portfolio_id,
            scope=OrderStateScope.OPEN,
            filters=filters,
        )
        registered_ids = {order_id for order_id, _number in self._orders}
        leaked = [
            order
            for order in remaining.items
            if str(getattr(order, "id", None)) in registered_ids
        ]
        if leaked:
            ids = ", ".join(str(order.id) for order in leaked)
            raise AssertionError(
                f"cleanup_registry: leaked orders not cancelled: {ids}"
            )
