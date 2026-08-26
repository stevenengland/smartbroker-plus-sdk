"""Builders for the order resources under test, with the guarded transport defaulted.

The order and order-modification resources take a second, guarded transport in
their constructor. Almost no test in this package asserts anything about it:
naming it at every call site couples the test to a collaborator its assertions
never mention, and turns any later change to that collaborator into a
sweeping, unreviewable edit.

These builders default it. A test names the guarded transport only when the
dispatch through it is the thing being asserted, and then it asks
:func:`guarded_transport` for a stub rather than reaching for the class.
"""

from __future__ import annotations

from typing import Optional, cast

import httpx
from mockito import mock, when

from smartbroker_plus_sdk._resources._order_modifications import OrderModifications
from smartbroker_plus_sdk._resources._order_modifications_async import (
    AsyncOrderModifications,
)
from smartbroker_plus_sdk._resources._orders import Orders
from smartbroker_plus_sdk._resources._orders_async import AsyncOrders
from smartbroker_plus_sdk._transport._auth_policy import (
    ApiKeyBearerPolicy,
    AsyncApiKeyBearerPolicy,
)
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)
from smartbroker_plus_sdk._transport._two_factor_guard import (
    AsyncTwoFactorGuardedHttpTransport,
    TwoFactorGuardedHttpTransport,
)
from tests.resources._stub_credentials import (  # private-import-allow: test-suite-internal helper
    API_KEY,
    BEARER,
)


def guarded_transport() -> TwoFactorGuardedHttpTransport:
    """Return a stub guarded transport that answers every request with ``None``.

    Tests asserting a dispatch re-stub ``request`` with their own answer; the
    default keeps a resource that reaches for the transport incidentally from
    blowing up on an unstubbed call.
    """
    stub = cast(TwoFactorGuardedHttpTransport, mock(TwoFactorGuardedHttpTransport))
    when(stub).request(...).thenReturn(None)
    return stub


def async_guarded_transport() -> AsyncTwoFactorGuardedHttpTransport:
    """Return the async counterpart of :func:`guarded_transport`."""
    stub = cast(
        AsyncTwoFactorGuardedHttpTransport,
        mock(AsyncTwoFactorGuardedHttpTransport),
    )
    when(stub).request(...).thenReturn(None)
    return stub


def sync_transport(raw: httpx.Client) -> HttpTransport:
    """Wrap a mocked httpx client in the transport every resource test uses."""
    return HttpTransport(client=raw, auth=ApiKeyBearerPolicy(API_KEY, BEARER))


def async_transport(raw: httpx.AsyncClient) -> AsyncHttpTransport:
    """Wrap a mocked async httpx client in the transport every resource test uses."""
    return AsyncHttpTransport(client=raw, auth=AsyncApiKeyBearerPolicy(API_KEY, BEARER))


def sync_orders(
    raw: httpx.Client,
    guarded: Optional[TwoFactorGuardedHttpTransport] = None,
) -> Orders:
    """Build the orders resource over a mocked httpx client."""
    return sync_orders_with_transport(sync_transport(raw), guarded)


def async_orders(
    raw: httpx.AsyncClient,
    guarded: Optional[AsyncTwoFactorGuardedHttpTransport] = None,
) -> AsyncOrders:
    """Build the async orders resource over a mocked async httpx client."""
    return async_orders_with_transport(async_transport(raw), guarded)


def sync_orders_with_transport(
    http: HttpTransport,
    guarded: Optional[TwoFactorGuardedHttpTransport] = None,
) -> Orders:
    """Build the orders resource over an already-mocked transport."""
    return Orders(http, http_guard=guarded or guarded_transport())


def async_orders_with_transport(
    http: AsyncHttpTransport,
    guarded: Optional[AsyncTwoFactorGuardedHttpTransport] = None,
) -> AsyncOrders:
    """Build the async orders resource over an already-mocked transport."""
    return AsyncOrders(http, http_guard=guarded or async_guarded_transport())


def sync_order_modifications(
    raw: httpx.Client,
    guarded: Optional[TwoFactorGuardedHttpTransport] = None,
) -> OrderModifications:
    """Build the order-modification resource over a mocked httpx client."""
    return OrderModifications(
        sync_transport(raw), http_guard=guarded or guarded_transport()
    )


def async_order_modifications(
    raw: httpx.AsyncClient,
    guarded: Optional[AsyncTwoFactorGuardedHttpTransport] = None,
) -> AsyncOrderModifications:
    """Build the async order-modification resource over a mocked async httpx client."""
    return AsyncOrderModifications(
        async_transport(raw), http_guard=guarded or async_guarded_transport()
    )
