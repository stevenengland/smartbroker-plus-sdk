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


def test_register_then_cancel_all_invokes_cancel_per_id() -> None:
    try:
        client = _make_fake_client()
        when(client.orders).cancel("P-MUT", "o1").thenReturn(None)
        when(client.orders).cancel("P-MUT", "o2").thenReturn(None)

        reg = CleanupRegistry(portfolio_id="P-MUT")
        reg.register("o1")
        reg.register("o2")
        reg.cancel_all(client, logging.getLogger("test"))

        verify(client.orders, times=1).cancel("P-MUT", "o1")
        verify(client.orders, times=1).cancel("P-MUT", "o2")
    finally:
        unstub()


def test_cancel_all_tolerates_404(caplog: pytest.LogCaptureFixture) -> None:
    try:
        client = _make_fake_client()
        when(client.orders).cancel("P-MUT", "o1").thenRaise(NotFoundError("gone"))
        when(client.orders).cancel("P-MUT", "o2").thenReturn(None)

        reg = CleanupRegistry(portfolio_id="P-MUT")
        reg.register("o1")
        reg.register("o2")
        with caplog.at_level(logging.WARNING):
            reg.cancel_all(client, logging.getLogger("cleanup"))

        verify(client.orders, times=1).cancel("P-MUT", "o2")
        assert any("o1" in r.message for r in caplog.records)
    finally:
        unstub()


def test_cancel_all_logs_other_errors_and_continues(
    caplog: pytest.LogCaptureFixture,
) -> None:
    try:
        client = _make_fake_client()
        when(client.orders).cancel("P-MUT", "o1").thenRaise(RuntimeError("boom"))
        when(client.orders).cancel("P-MUT", "o2").thenReturn(None)

        reg = CleanupRegistry(portfolio_id="P-MUT")
        reg.register("o1")
        reg.register("o2")
        with caplog.at_level(logging.ERROR):
            reg.cancel_all(client, logging.getLogger("cleanup"))

        verify(client.orders, times=1).cancel("P-MUT", "o2")
        assert any("o1" in r.message and "boom" in r.message for r in caplog.records)
    finally:
        unstub()


def test_assert_drained_passes_when_no_registered_id_present() -> None:
    try:
        client = _make_fake_client()
        when(client.orders).list("P-MUT", scope=ANY, filters=ANY).thenReturn(
            SimpleNamespace(items=[], size=0, total=0),
        )

        reg = CleanupRegistry(portfolio_id="P-MUT")
        reg.register("o1")
        reg.register("o2")
        reg.assert_drained(client, logging.getLogger("test"))
    finally:
        unstub()


def test_assert_drained_raises_on_leak() -> None:
    try:
        client = _make_fake_client()
        when(client.orders).list("P-MUT", scope=ANY, filters=ANY).thenReturn(
            SimpleNamespace(
                items=[SimpleNamespace(id="o1"), SimpleNamespace(id="o3")],
                size=2,
                total=2,
            ),
        )

        reg = CleanupRegistry(portfolio_id="P-MUT")
        reg.register("o1")
        reg.register("o2")
        with pytest.raises(AssertionError, match="o1"):
            reg.assert_drained(client, logging.getLogger("test"))
    finally:
        unstub()
