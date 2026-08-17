"""Unit tests for the mutating-tier budget-safe round-trip helpers.

Covers :func:`poll_until_executed` (settlement polling, terminal-state
handling) and :func:`place_market` (calculate → place → register).
"""

from __future__ import annotations

import logging
import time
from types import SimpleNamespace
from typing import cast

import pytest
from mockito import ANY, mock, unstub, verify, when

from smartbroker_plus_sdk import SmartbrokerClient
from tests.sandbox.mutating._assets import (  # private-import-allow: test-suite-internal helper
    MERCEDES_BENZ_GETTEX,
)
from tests.sandbox.mutating._cleanup_registry import (  # private-import-allow: test-suite-internal helper
    CleanupRegistry,
)
from tests.sandbox.mutating._round_trip import (  # private-import-allow: test-suite-internal helper
    place_market,
    poll_until_executed,
)


def _client() -> SimpleNamespace:
    return SimpleNamespace(orders=mock())


def _order(status: str) -> SimpleNamespace:
    """An ``orders.get`` result whose single item carries ``status``."""
    return SimpleNamespace(items=[SimpleNamespace(status=status)])


class TestPollUntilExecuted:
    def teardown_method(self) -> None:
        unstub()

    def test_returns_once_the_order_reaches_executed(self) -> None:
        client = _client()
        when(client.orders).get("P-MUT", "n-1").thenReturn(_order("EXECUTED"))

        poll_until_executed(cast(SmartbrokerClient, client), "P-MUT", "n-1")

        verify(client.orders, times=1).get("P-MUT", "n-1")

    def test_raises_when_the_order_is_cancelled(self) -> None:
        client = _client()
        when(client.orders).get("P-MUT", "n-1").thenReturn(_order("CANCELLED"))

        with pytest.raises(AssertionError, match="cancelled"):
            poll_until_executed(cast(SmartbrokerClient, client), "P-MUT", "n-1")

    def test_raises_when_the_order_never_settles(self) -> None:
        client = _client()
        when(client.orders).get("P-MUT", "n-1").thenReturn(_order("OPEN"))
        when(time).sleep(...).thenReturn(None)

        with pytest.raises(AssertionError, match="did not settle"):
            poll_until_executed(cast(SmartbrokerClient, client), "P-MUT", "n-1")


class TestPlaceMarket:
    def teardown_method(self) -> None:
        unstub()

    def test_calculates_places_and_registers_the_order(self) -> None:
        client = _client()
        when(client.orders).calculate("P-MUT", ANY).thenReturn(
            SimpleNamespace(order_data=mock()),
        )
        when(client.orders).place("P-MUT", ANY).thenReturn(
            SimpleNamespace(id=5, number="9"),
        )
        registry = CleanupRegistry(portfolio_id="P-MUT")

        order = place_market(
            cast(SmartbrokerClient, client),
            "P-MUT",
            registry,
            asset=MERCEDES_BENZ_GETTEX,
            direction="SELL",
            units=1.0,
            account_lookup=lambda _cls: None,
        )

        assert order.number == "9"
        registry.cancel_all(client, logging.getLogger("test"))
        verify(client.orders, times=1).cancel("P-MUT", "9")

    def test_registers_the_market_order_for_drain_accounting(self) -> None:
        """A MARKET order that never filled is still reported as a leak.

        While the venue is open it settles on placement and the flatten
        recovers the position it opened. While the venue is shut it rests
        instead, and cleanup's cancel is what recovers it. Either way the
        registration has to reach ``assert_drained``, which is the only
        thing that notices a MARKET order still sitting open.
        """
        client = _client()
        when(client.orders).calculate("P-MUT", ANY).thenReturn(
            SimpleNamespace(order_data=mock()),
        )
        when(client.orders).place("P-MUT", ANY).thenReturn(
            SimpleNamespace(id=5, number="9"),
        )
        when(client.orders).list("P-MUT", scope=ANY, filters=ANY).thenReturn(
            SimpleNamespace(
                items=[SimpleNamespace(id=5, number="9")],
                size=1,
                total=1,
            ),
        )
        when(time).sleep(...).thenReturn(None)
        registry = CleanupRegistry(portfolio_id="P-MUT")

        place_market(
            cast(SmartbrokerClient, client),
            "P-MUT",
            registry,
            asset=MERCEDES_BENZ_GETTEX,
            direction="BUY",
            units=1.0,
            account_lookup=lambda _cls: None,
        )

        with pytest.raises(AssertionError, match="5"):
            registry.assert_drained(client, logging.getLogger("test"))
