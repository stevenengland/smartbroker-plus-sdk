"""Wire-level tests for ``client.health``, sync and async."""

import pytest

from tests._fake_broker import (
    B2B,
    FakeBroker,
)
from tests._public_client import (
    BASE_URL,
    async_wire_client,
    wire_client,
)
from tests.resources._stub_credentials import (
    default_headers,
)

_HEALTH_PATH = f"{B2B}/health"
_HEALTH_URL = f"{BASE_URL}{_HEALTH_PATH}"


async def _check(flavour: str) -> FakeBroker:
    broker = FakeBroker()
    broker.on("GET", _HEALTH_PATH, json={})
    if flavour == "sync":
        wire_client(broker).health.check()
    else:
        await async_wire_client(broker).health.check()
    return broker


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", ["sync", "async"])
class TestHealthCheck:
    """``health.check`` sends one bare, authenticated ``GET``."""

    async def test_sends_get_to_health_endpoint(self, flavour: str) -> None:
        broker = await _check(flavour)

        assert [(request.method, str(request.url)) for request in broker.requests] == [
            ("GET", _HEALTH_URL),
        ]

    async def test_sends_bearer_and_no_body(self, flavour: str) -> None:
        sent = (await _check(flavour)).requests

        assert sent[0].headers["Authorization"] == default_headers()["Authorization"]
        assert sent[0].content == b""
