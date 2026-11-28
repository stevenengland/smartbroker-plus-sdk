"""Build the public clients over the fake network, signed in.

Tests reach the SDK through ``SmartbrokerClient`` and its async twin, the way
a caller does. What differs between them is only what the server answers, and
that is a :class:`tests._fake_broker.FakeBroker`: the test registers the
routes it expects, builds a client over the broker here, and asserts on the
requests the broker recorded. A request no route answers raises into the
caller, so a client that strays from the expected URL fails the test.

``signed_in`` is the one construction every builder shares: a client over a
given ``httpx`` client, holding a bearer that needs no refresh.
"""

import asyncio
import time
from collections.abc import Callable, Generator
from typing import Union, overload

import httpx
import pytest
from mockito import when

from smartbroker_plus_sdk import AsyncSmartbrokerClient, SmartbrokerClient
from tests._fake_broker import (
    FakeBroker,
)
from tests.resources._stub_credentials import (
    BEARER,
)

BASE_URL = "https://api.example.com"
TOKEN_URL = "https://auth.example.com/realms/test/protocol/openid-connect/token"
REFRESH_TOKEN = "refresh"  # pragma: allowlist secret
# Comfortably past the 60 s refresh margin, so no token POST goes out.
CREDENTIAL_LIFETIME_S = 300

AnyClient = Union[SmartbrokerClient, AsyncSmartbrokerClient]


@overload
def signed_in(
    client_cls: type[SmartbrokerClient], raw: httpx.Client
) -> SmartbrokerClient: ...


@overload
def signed_in(
    client_cls: type[AsyncSmartbrokerClient], raw: httpx.AsyncClient
) -> AsyncSmartbrokerClient: ...


def signed_in(
    client_cls: Callable[..., AnyClient],
    raw: Union[httpx.Client, httpx.AsyncClient],
) -> AnyClient:
    """Build a client over ``raw``, holding a bearer that needs no refresh.

    Args:
        client_cls: ``SmartbrokerClient`` or ``AsyncSmartbrokerClient``.
        raw: The ``httpx`` client of the matching flavour to send through.

    Returns:
        The signed-in client.
    """
    client = client_cls(BASE_URL, TOKEN_URL, httpx_client=raw)
    client.set_credentials(BEARER, REFRESH_TOKEN, CREDENTIAL_LIFETIME_S)
    return client


def wire_client(broker: FakeBroker) -> SmartbrokerClient:
    """Build a signed-in client whose every request ends at ``broker``.

    Args:
        broker: The fake network; it records what the client sends.

    Returns:
        The client.
    """
    raw = httpx.Client(base_url=BASE_URL, transport=httpx.MockTransport(broker))
    return signed_in(SmartbrokerClient, raw)


def async_wire_client(broker: FakeBroker) -> AsyncSmartbrokerClient:
    """Build a signed-in async client whose every request ends at ``broker``.

    Args:
        broker: The fake network; it records what the client sends.

    Returns:
        The client.
    """
    raw = httpx.AsyncClient(base_url=BASE_URL, transport=httpx.MockTransport(broker))
    return signed_in(AsyncSmartbrokerClient, raw)


@pytest.fixture
def recorded_sleeps() -> Generator[list[float]]:
    """Make retry backoff instant, and record each delay it asked for.

    Stubs ``time.sleep`` and ``asyncio.sleep``; the autouse ``unstub``
    fixture restores both. Import it into a conftest to use it.

    Yields:
        The delays, in seconds, in the order they were requested.
    """
    delays: list[float] = []

    async def _no_wait(delay: float) -> None:
        delays.append(delay)

    when(time).sleep(...).thenAnswer(delays.append)
    when(asyncio).sleep(...).thenAnswer(_no_wait)
    yield delays
