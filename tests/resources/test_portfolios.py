"""Wire-level tests for ``client.portfolios``, sync and async."""

from typing import Any

import pytest

from smartbroker_plus_sdk import Portfolio
from tests._fake_broker import (
    B2B,
    FakeBroker,
)
from tests._public_client import (
    BASE_URL,
    async_wire_client,
    wire_client,
)
from tests._wire_shapes import (
    portfolio_json,
)

_PORTFOLIOS_PATH = f"{B2B}/portfolios"
_PORTFOLIOS_URL = f"{BASE_URL}{_PORTFOLIOS_PATH}"


async def _get_portfolios(
    flavour: str, body: Any
) -> tuple[list[Portfolio], FakeBroker]:
    broker = FakeBroker()
    broker.on("GET", _PORTFOLIOS_PATH, json=body)
    if flavour == "sync":
        return wire_client(broker).portfolios.get_portfolios(), broker
    return await async_wire_client(broker).portfolios.get_portfolios(), broker


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", ["sync", "async"])
class TestGetPortfolios:
    """``portfolios.get_portfolios`` lists the caller's portfolios."""

    async def test_sends_get_to_portfolios_endpoint(self, flavour: str) -> None:
        _, broker = await _get_portfolios(flavour, [])

        assert [(request.method, str(request.url)) for request in broker.requests] == [
            ("GET", _PORTFOLIOS_URL),
        ]

    async def test_empty_list_returns_empty_list(self, flavour: str) -> None:
        result, _ = await _get_portfolios(flavour, [])

        assert result == []

    async def test_returns_parsed_portfolios(self, flavour: str) -> None:
        body = [portfolio_json(id="P-100", value=50000.0)]

        result, _ = await _get_portfolios(flavour, body)

        assert len(result) == 1
        assert isinstance(result[0], Portfolio)
        assert result[0].id == "P-100"
        assert result[0].currency == "EUR"
