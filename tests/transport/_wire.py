"""Drive either client flavour over the fake network, for the transport tests.

The transport is reached the way a caller reaches it: through a resource call
on ``SmartbrokerClient`` or ``AsyncSmartbrokerClient``. Each test names the
flavour, the call and what the server answers; this module builds the client
over a :class:`tests._fake_broker.FakeBroker`, routes the call's endpoint on
it, and settles the call whichever flavour it is. A bearer refresh travels
over the same ``httpx`` client and is answered by the broker's built-in
authorization server.

One resource call stands in for each transport entry point:

==============  ==============================================
Entry point     Resource call
==============  ==============================================
GET, one model  ``profile.get_account_numbers``
GET, list       ``portfolios.get_portfolios``
GET, no body    ``health.check``
POST            ``orders.calculate``
DELETE          ``orders.cancel``
==============  ==============================================
"""

from __future__ import annotations

import inspect
import logging
import re
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from mockito import when

from smartbroker_plus_sdk import AsyncSmartbrokerClient, SmartbrokerClient
from smartbroker_plus_sdk.trading import (
    OrderDirection,
    OrderModel,
    OrderRequest,
)
from tests._fake_broker import (
    B2B,
    FakeBroker,
    Route,
)
from tests._public_client import (
    BASE_URL,
    CREDENTIAL_LIFETIME_S,
    REFRESH_TOKEN,
    TOKEN_URL,
    async_wire_client,
    signed_in,
    wire_client,
)
from tests._wire_shapes import (
    account_numbers_json,
    calculation_json,
    portfolio_json,
)
from tests.resources._stub_credentials import (
    BEARER,
)

SYNC = "sync"
ASYNC = "async"
FLAVOURS = (SYNC, ASYNC)

TRANSPORT_LOGGER = "smartbroker_plus_sdk._transport._http_transport"
DUMP_LOGGERS = {
    SYNC: "smartbroker_plus_sdk._transport._logging_transport",
    ASYNC: "smartbroker_plus_sdk._transport._logging_transport_async",
}

PORTFOLIO_ID = "8904485001"
ACCOUNT_NUMBER = "DE0001234567"  # pragma: allowlist secret
ORDER_NUMBER = "ORD-1"
PROFILE_PATH = f"{B2B}/profiles/me/account-numbers"
PORTFOLIOS_PATH = f"{B2B}/portfolios"
HEALTH_PATH = f"{B2B}/health"
CALCULATE_PATH = f"{B2B}/portfolios/{PORTFOLIO_ID}/orders/calculate/basic"
CANCEL_PATH = f"{B2B}/portfolios/{PORTFOLIO_ID}/orders/{ORDER_NUMBER}"

# The transport's log-line formats.
EXHAUSTED_LINE = re.compile(r"^retry exhausted for (\w+) (\S+) after (\d+) attempts$")
HEARTBEAT = re.compile(r"^HTTP (\w+) (\S+) -> (\d+) \((\d+) ms\)$")


def transport_lines(caplog: pytest.LogCaptureFixture, level: int) -> list[str]:
    """Messages the transport logged at exactly ``level``."""
    return [
        record.getMessage()
        for record in caplog.records
        if record.name == TRANSPORT_LOGGER and record.levelno == level
    ]


def exhausted_lines(caplog: pytest.LogCaptureFixture) -> list[str]:
    """The retry-exhausted WARNINGs the transport logged."""
    return [
        line
        for line in transport_lines(caplog, logging.WARNING)
        if EXHAUSTED_LINE.match(line)
    ]


# A resource call on either flavour of client: the sync client returns the
# result, the async one an awaitable that ``settle`` resolves.
Call = Callable[[Any], object]


def order_request() -> OrderRequest:
    """A basic order for ``orders.calculate``.

    Returns:
        The order request.
    """
    return OrderRequest(
        direction=OrderDirection.BUY,
        isin="US67066G1040",
        exchange="NAD",
        model=OrderModel.MARKET,
        units=1.0,
    )


def get_one(client: Any) -> object:
    """GET answered by one model."""
    return client.profile.get_account_numbers()


def get_list(client: Any) -> object:
    """GET answered by a list of models."""
    return client.portfolios.get_portfolios()


def get_void(client: Any) -> object:
    """GET answered without a body."""
    return client.health.check()


def post(client: Any) -> object:
    """POST answered by one model."""
    return client.orders.calculate(PORTFOLIO_ID, order_request())


def delete(client: Any) -> object:
    """DELETE answered without a body."""
    return client.orders.cancel(PORTFOLIO_ID, ORDER_NUMBER)


_ENDPOINTS: dict[Call, tuple[str, str]] = {
    get_one: ("GET", PROFILE_PATH),
    get_list: ("GET", PORTFOLIOS_PATH),
    get_void: ("GET", HEALTH_PATH),
    post: ("POST", CALCULATE_PATH),
    delete: ("DELETE", CANCEL_PATH),
}

_SUCCESS_BODIES: dict[Call, object] = {
    get_one: account_numbers_json(),
    get_list: [portfolio_json()],
    post: calculation_json(),
}


def answer(broker: FakeBroker, call: Call, **response: Any) -> Route:
    """Route the call's endpoint on ``broker``.

    Args:
        broker: The fake network.
        call: One of ``get_one``, ``get_list``, ``get_void``, ``post``,
            ``delete``.
        **response: What the endpoint answers, as for :meth:`FakeBroker.on`.

    Returns:
        The route.
    """
    method, path = _ENDPOINTS[call]
    return broker.on(method, path, **response)


def answer_success(broker: FakeBroker, call: Call) -> Route:
    """Route the call's endpoint on ``broker`` to the 2xx answer it parses.

    Args:
        broker: The fake network.
        call: One of ``get_one``, ``get_list``, ``get_void``, ``post``,
            ``delete``.

    Returns:
        The route.
    """
    body = _SUCCESS_BODIES.get(call)
    if body is None:
        return answer(broker, call, status=204)
    return answer(broker, call, json=body)


def client_for(flavour: str, broker: FakeBroker) -> Any:
    """Build a signed-in client of the flavour over ``broker``.

    Args:
        flavour: ``SYNC`` or ``ASYNC``.
        broker: The fake network; it records what the client sends.

    Returns:
        The client.
    """
    if flavour == SYNC:
        return wire_client(broker)
    return async_wire_client(broker)


def _raise_for_status(response: httpx.Response) -> None:
    response.raise_for_status()


async def _araise_for_status(response: httpx.Response) -> None:
    response.raise_for_status()


def raising_http_client(
    flavour: str, handler: Callable[[httpx.Request], httpx.Response]
) -> Any:
    """Build an ``httpx`` client that raises for every error status.

    Args:
        flavour: ``SYNC`` or ``ASYNC``.
        handler: Answers every request the client sends.

    Returns:
        The ``httpx`` client of the flavour.
    """
    transport = httpx.MockTransport(handler)
    if flavour == SYNC:
        return httpx.Client(
            base_url=BASE_URL,
            transport=transport,
            event_hooks={"response": [_raise_for_status]},
        )
    return httpx.AsyncClient(
        base_url=BASE_URL,
        transport=transport,
        event_hooks={"response": [_araise_for_status]},
    )


def raising_client(flavour: str, broker: FakeBroker) -> Any:
    """Build a client over an ``httpx`` client that raises for every error status.

    Args:
        flavour: ``SYNC`` or ``ASYNC``.
        broker: The fake network; it records what the client sends.

    Returns:
        The signed-in client.
    """
    client_cls = SmartbrokerClient if flavour == SYNC else AsyncSmartbrokerClient
    return signed_in(client_cls, raising_http_client(flavour, broker))


def owned_client(
    flavour: str,
    broker: FakeBroker,
    *,
    client_secret: str = "",
) -> Any:
    """Build a signed-in client that creates its own ``httpx`` client.

    Only such a client carries the SDK's wire-dump wrapper, so the network
    is cut one level lower: ``httpx``'s own connection transport is stubbed
    to hand every request the wrapper passes on to ``broker``.

    Args:
        flavour: ``SYNC`` or ``ASYNC``.
        broker: The fake network; it records what the client sends.
        client_secret: The OAuth client secret a token refresh sends.

    Returns:
        The client.
    """

    async def _answer_async(request: httpx.Request) -> httpx.Response:
        return broker(request)

    client: Any
    if flavour == SYNC:
        when(httpx.HTTPTransport).handle_request(...).thenAnswer(broker)
        client = SmartbrokerClient(
            BASE_URL, TOKEN_URL, client_id="cid", client_secret=client_secret
        )
    else:
        when(httpx.AsyncHTTPTransport).handle_async_request(...).thenAnswer(
            _answer_async
        )
        client = AsyncSmartbrokerClient(
            BASE_URL, TOKEN_URL, client_id="cid", client_secret=client_secret
        )
    client.set_credentials(BEARER, REFRESH_TOKEN, CREDENTIAL_LIFETIME_S)
    return client


async def settle(outcome: object) -> object:
    """Resolve a resource call's outcome, whichever flavour produced it.

    Args:
        outcome: What the call returned: a result, or an awaitable of one.

    Returns:
        The result.
    """
    if inspect.isawaitable(outcome):
        return await outcome
    return outcome


async def drive(flavour: str, broker: FakeBroker, call: Call) -> object:
    """Make one call on a fresh signed-in client over ``broker``.

    Args:
        flavour: ``SYNC`` or ``ASYNC``.
        broker: The fake network; read what was sent off it afterwards.
        call: The resource call.

    Returns:
        The call's result.
    """
    return await settle(call(client_for(flavour, broker)))


def expire_bearer(client: Any) -> None:
    """Seed a bearer that has already expired, so the next call refreshes it.

    A refresh that fails while the old bearer is still valid is absorbed;
    one that fails after it has expired reaches the caller.

    Args:
        client: The client to re-seed.
    """
    client.set_credentials(BEARER, REFRESH_TOKEN, 0)
