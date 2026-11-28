"""One builder for a signed-in client whose account-transactions calls are answered.

Every account-transactions test needs the same construction — a public client
over the fake network, both listing versions routed — differing only in the
JSON body the listing answers with. The stub hands back the client and the
requests the network recorded, so a test asserts what reached the wire.
"""

from typing import NamedTuple

import httpx

from smartbroker_plus_sdk import AsyncSmartbrokerClient, SmartbrokerClient
from tests._fake_broker import (
    FakeBroker,
)
from tests._public_client import (
    async_wire_client,
    wire_client,
)

V1_ROUTE = "/b2b/api/v1/portfolios/{portfolio}/accounttransactions/{account}"
V2_ROUTE = "/b2b/api/v2/portfolios/{portfolio}/account/{account}/transactions"


class SyncStub(NamedTuple):
    """A sync client and every request it sent."""

    client: SmartbrokerClient
    sent: list[httpx.Request]


class AsyncStub(NamedTuple):
    """An async client and every request it sent."""

    client: AsyncSmartbrokerClient
    sent: list[httpx.Request]


def _listing(json_body: object) -> FakeBroker:
    broker = FakeBroker()
    broker.on("GET", V1_ROUTE, json=json_body)
    broker.on("GET", V2_ROUTE, json=json_body)
    return broker


def sync_stub(json_body: object) -> SyncStub:
    """Build a sync client whose listing calls are answered with ``json_body``."""
    broker = _listing(json_body)
    return SyncStub(wire_client(broker), broker.requests)


def async_stub(json_body: object) -> AsyncStub:
    """Build an async client whose listing calls are answered with ``json_body``."""
    broker = _listing(json_body)
    return AsyncStub(async_wire_client(broker), broker.requests)
