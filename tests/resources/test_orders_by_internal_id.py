"""Tests for ``client.orders.get_by_internal_id``."""

import pytest

from smartbroker_plus_sdk import Order
from tests._fake_broker import (
    FakeBroker,
)
from tests._order_fixtures import (
    depot_booking_json,
)
from tests._public_client import (
    async_wire_client,
    wire_client,
)
from tests._wire_shapes import (
    order_json,
)
from tests.resources._sent import (
    assert_sent_once,
)

_PORTFOLIO = "P-1"
_INTERNAL_ID = 12345
_BY_INTERNAL_ID_PATH = f"/b2b/api/v1/portfolios/{_PORTFOLIO}/orders/byid/{_INTERNAL_ID}"


def _serving(body: dict[str, object]) -> FakeBroker:
    broker = FakeBroker()
    broker.on("GET", _BY_INTERNAL_ID_PATH, json=body)
    return broker


class TestOrdersGetByInternalIdFacade:
    """Orders.get_by_internal_id returns a bare Order, not the list wrapper."""

    def test_get_by_internal_id_returns_a_single_order(self) -> None:
        broker = _serving(order_json(id=_INTERNAL_ID))

        result = wire_client(broker).orders.get_by_internal_id(_PORTFOLIO, _INTERNAL_ID)

        assert isinstance(result, Order)
        assert result.id == _INTERNAL_ID
        assert_sent_once(broker, "GET", _BY_INTERNAL_ID_PATH)

    @pytest.mark.asyncio
    async def test_get_by_internal_id_async_returns_a_single_order(self) -> None:
        broker = _serving(order_json(id=_INTERNAL_ID))

        result = await async_wire_client(broker).orders.get_by_internal_id(
            _PORTFOLIO, _INTERNAL_ID
        )

        assert isinstance(result, Order)
        assert result.id == _INTERNAL_ID
        assert_sent_once(broker, "GET", _BY_INTERNAL_ID_PATH)

    def test_an_unsafe_portfolio_id_is_rejected_before_any_request(self) -> None:
        broker = FakeBroker()

        with pytest.raises(ValueError, match="invalid characters"):
            wire_client(broker).orders.get_by_internal_id("../evil", _INTERNAL_ID)

        assert broker.requests == []

    def test_an_empty_portfolio_id_is_rejected_before_any_request(self) -> None:
        broker = FakeBroker()

        with pytest.raises(ValueError, match="invalid characters"):
            wire_client(broker).orders.get_by_internal_id("", _INTERNAL_ID)

        assert broker.requests == []


class TestOrdersGetByInternalIdOnADepotBooking:
    """A depot booking is retrievable by its internal id like any order."""

    def test_get_by_internal_id_returns_the_booking(self) -> None:
        broker = _serving(depot_booking_json(id=_INTERNAL_ID))

        result = wire_client(broker).orders.get_by_internal_id(_PORTFOLIO, _INTERNAL_ID)

        assert result.number == "BOOK-001"
        assert result.exchange is None

    @pytest.mark.asyncio
    async def test_get_by_internal_id_returns_the_booking_async(self) -> None:
        broker = _serving(depot_booking_json(id=_INTERNAL_ID))

        result = await async_wire_client(broker).orders.get_by_internal_id(
            _PORTFOLIO, _INTERNAL_ID
        )

        assert result.number == "BOOK-001"
        assert result.exchange is None
