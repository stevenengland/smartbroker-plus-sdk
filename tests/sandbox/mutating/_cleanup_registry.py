"""Session-scoped cleanup registry for the mutating sandbox tier.

The :class:`CleanupRegistry` tracks every order id placed during a mutating
run and cancels them on teardown. Cancellation is idempotent (404 is
tolerated) and per-id failures are logged so they never suppress the
original test failure. After cancellation, :meth:`assert_drained` queries
the open orders and raises if any registered id is still present.
"""

from __future__ import annotations

import logging
from typing import Any, List

from smartbroker_plus_sdk._exceptions import NotFoundError
from smartbroker_plus_sdk._models._common import (
    OrderDirectionFilter,
    OrderStateScope,
)
from smartbroker_plus_sdk._resources._orders_requests import OrderListFilters


class CleanupRegistry:
    """Tracks registered order ids and cancels them on teardown."""

    def __init__(self, *, portfolio_id: str) -> None:
        self.portfolio_id = portfolio_id
        self._ids: List[str] = []

    def register(self, order_id: str) -> None:
        """Add ``order_id`` to the set scheduled for cancellation on teardown."""
        self._ids.append(order_id)

    def cancel_all(self, client: Any, logger: logging.Logger) -> None:
        """Cancel every registered order, tolerating 404 and logging other errors."""
        for oid in list(self._ids):
            try:
                client.orders.cancel(self.portfolio_id, oid)
            except NotFoundError:
                logger.warning("cleanup_registry: order %s already absent (404)", oid)
            except Exception as exc:
                logger.error("cleanup_registry: cancel %s failed: %s", oid, exc)

    def assert_drained(self, client: Any, logger: logging.Logger) -> None:
        """Raise ``AssertionError`` if any registered id remains in ``orders.list``."""
        filters = OrderListFilters(order_direction=OrderDirectionFilter.ALL)
        remaining = client.orders.list(
            self.portfolio_id,
            scope=OrderStateScope.OPEN,
            filters=filters,
        )
        registered = set(self._ids)
        leaked = [
            order
            for order in remaining.items
            if getattr(order, "id", None) in registered
        ]
        if leaked:
            ids = ", ".join(str(order.id) for order in leaked)
            raise AssertionError(
                f"cleanup_registry: leaked orders not cancelled: {ids}"
            )
