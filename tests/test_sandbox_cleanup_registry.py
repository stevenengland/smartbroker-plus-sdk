from __future__ import annotations

import logging
from types import SimpleNamespace

import pytest
from mockito import ANY, mock, unstub, verify, when

from smartbroker_plus_sdk._exceptions import NotFoundError
from tests.sandbox.mutating._cleanup_registry import CleanupRegistry


def _make_fake_client() -> SimpleNamespace:
    """Return a SmartbrokerClient-shaped fake whose ``orders`` is mockito-stubbable."""
    orders = mock()
    return SimpleNamespace(orders=orders)


def test_register_then_cancel_all_cancels_by_order_number() -> None:
    try:
        client = _make_fake_client()
        when(client.orders).cancel("P-MUT", "9001").thenReturn(None)
        when(client.orders).cancel("P-MUT", "9002").thenReturn(None)

        reg = CleanupRegistry(portfolio_id="P-MUT")
        reg.register(order_id="1001", order_number="9001")
        reg.register(order_id="1002", order_number="9002")
        reg.cancel_all(client, logging.getLogger("test"))

        verify(client.orders, times=1).cancel("P-MUT", "9001")
        verify(client.orders, times=1).cancel("P-MUT", "9002")
    finally:
        unstub()


def test_cancel_all_tolerates_404(caplog: pytest.LogCaptureFixture) -> None:
    try:
        client = _make_fake_client()
        when(client.orders).cancel("P-MUT", "9001").thenRaise(NotFoundError("gone"))
        when(client.orders).cancel("P-MUT", "9002").thenReturn(None)

        reg = CleanupRegistry(portfolio_id="P-MUT")
        reg.register(order_id="1001", order_number="9001")
        reg.register(order_id="1002", order_number="9002")
        with caplog.at_level(logging.WARNING):
            reg.cancel_all(client, logging.getLogger("cleanup"))

        verify(client.orders, times=1).cancel("P-MUT", "9002")
        assert any("9001" in r.message for r in caplog.records)
    finally:
        unstub()


def test_cancel_all_logs_other_errors_and_continues(
    caplog: pytest.LogCaptureFixture,
) -> None:
    try:
        client = _make_fake_client()
        when(client.orders).cancel("P-MUT", "9001").thenRaise(RuntimeError("boom"))
        when(client.orders).cancel("P-MUT", "9002").thenReturn(None)

        reg = CleanupRegistry(portfolio_id="P-MUT")
        reg.register(order_id="1001", order_number="9001")
        reg.register(order_id="1002", order_number="9002")
        with caplog.at_level(logging.ERROR):
            reg.cancel_all(client, logging.getLogger("cleanup"))

        verify(client.orders, times=1).cancel("P-MUT", "9002")
        assert any("9001" in r.message and "boom" in r.message for r in caplog.records)
    finally:
        unstub()


def test_assert_drained_passes_when_no_registered_order_present() -> None:
    try:
        client = _make_fake_client()
        when(client.orders).list("P-MUT", scope=ANY, filters=ANY).thenReturn(
            SimpleNamespace(items=[], size=0, total=0),
        )

        reg = CleanupRegistry(portfolio_id="P-MUT")
        reg.register(order_id="1001", order_number="9001")
        reg.register(order_id="1002", order_number="9002")
        reg.assert_drained(client, logging.getLogger("test"))
    finally:
        unstub()


def test_assert_drained_matches_by_order_id_not_number() -> None:
    """A leaked order is detected by its integer ``id``, never its ``number``.

    The open-orders listing returns real ``Order``-shaped objects whose
    ``id`` is an ``int``; the registry stores the id as a ``str``. The
    drain check must bridge that gap, and must key on the id — an order
    still open under a *number* that happens to equal another order's id
    must not be mistaken for a leak.
    """
    try:
        client = _make_fake_client()
        when(client.orders).list("P-MUT", scope=ANY, filters=ANY).thenReturn(
            SimpleNamespace(
                items=[SimpleNamespace(id=1001, number="9001")],
                size=1,
                total=1,
            ),
        )

        reg = CleanupRegistry(portfolio_id="P-MUT")
        reg.register(order_id="1001", order_number="9001")
        with pytest.raises(AssertionError, match="1001"):
            reg.assert_drained(client, logging.getLogger("test"))
    finally:
        unstub()


def test_assert_drained_ignores_order_whose_number_collides_with_a_registered_id() -> (
    None
):
    try:
        client = _make_fake_client()
        when(client.orders).list("P-MUT", scope=ANY, filters=ANY).thenReturn(
            SimpleNamespace(
                items=[SimpleNamespace(id=7777, number="1001")],
                size=1,
                total=1,
            ),
        )

        reg = CleanupRegistry(portfolio_id="P-MUT")
        reg.register(order_id="1001", order_number="9001")
        reg.assert_drained(client, logging.getLogger("test"))
    finally:
        unstub()
