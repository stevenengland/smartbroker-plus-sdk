"""Builders for the order resources under test.

The order and order-modification resources take the same bearer transport as
every other resource. These builders wrap a mocked httpx client in the
transport the resource tests share, so a test names only the client whose
calls it asserts.
"""

from __future__ import annotations

import httpx

from smartbroker_plus_sdk._resources._order_modifications import OrderModifications
from smartbroker_plus_sdk._resources._order_modifications_async import (
    AsyncOrderModifications,
)
from smartbroker_plus_sdk._resources._orders import Orders
from smartbroker_plus_sdk._resources._orders_async import AsyncOrders
from smartbroker_plus_sdk._transport._auth_policy import (
    AsyncBearerOnlyPolicy,
    BearerOnlyPolicy,
)
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)
from tests.resources._stub_credentials import (  # private-import-allow: test-suite-internal helper
    BEARER,
)


def sync_transport(raw: httpx.Client) -> HttpTransport:
    """Wrap a mocked httpx client in the transport every resource test uses."""
    return HttpTransport(client=raw, auth=BearerOnlyPolicy(BEARER))


def async_transport(raw: httpx.AsyncClient) -> AsyncHttpTransport:
    """Wrap a mocked async httpx client in the transport every resource test uses."""
    return AsyncHttpTransport(client=raw, auth=AsyncBearerOnlyPolicy(BEARER))


def sync_orders(raw: httpx.Client) -> Orders:
    """Build the orders resource over a mocked httpx client."""
    return Orders(sync_transport(raw))


def async_orders(raw: httpx.AsyncClient) -> AsyncOrders:
    """Build the async orders resource over a mocked async httpx client."""
    return AsyncOrders(async_transport(raw))


def sync_order_modifications(raw: httpx.Client) -> OrderModifications:
    """Build the order-modification resource over a mocked httpx client."""
    return OrderModifications(sync_transport(raw))


def async_order_modifications(raw: httpx.AsyncClient) -> AsyncOrderModifications:
    """Build the async order-modification resource over a mocked async httpx client."""
    return AsyncOrderModifications(async_transport(raw))
