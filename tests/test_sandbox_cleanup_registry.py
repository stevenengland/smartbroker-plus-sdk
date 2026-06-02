from __future__ import annotations

import logging
import time
from types import SimpleNamespace

import pytest
from mockito import ANY, mock, unstub, verify, when

from smartbroker_plus_sdk import NotFoundError
from tests.sandbox.mutating._assets import (  # private-import-allow: test-suite-internal helper
    MERCEDES_BENZ_GETTEX,
)
from tests.sandbox.mutating._cleanup_registry import (  # private-import-allow: test-suite-internal helper
    _DRAIN_POLL_MAX,
    CleanupRegistry,
)


def _make_fake_client() -> SimpleNamespace:
    """Return a SmartbrokerClient-shaped fake with stubbable resources."""
    return SimpleNamespace(orders=mock(), positions=mock())


def _depot(*positions: object) -> SimpleNamespace:
    """A ``positions.get_positions`` result wrapping ``positions``."""
    return SimpleNamespace(items=list(positions))


def _position(isin: str, units: float) -> SimpleNamespace:
    """A ``Position``-shaped fake carrying just the fields the flatten reads."""
    return SimpleNamespace(isin=isin, units=units)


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
        when(time).sleep(ANY).thenReturn(None)

        reg = CleanupRegistry(portfolio_id="P-MUT")
        reg.register(order_id="1001", order_number="9001")
        with pytest.raises(AssertionError, match="1001"):
            reg.assert_drained(client, logging.getLogger("test"))

        verify(client.orders, times=_DRAIN_POLL_MAX).list(
            "P-MUT", scope=ANY, filters=ANY
        )
    finally:
        unstub()


def test_assert_drained_tolerates_late_cancel_propagation() -> None:
    """A registered order still listed right after ``cancel_all`` but gone
    on a re-list is not a leak — the drain check polls before raising.
    """
    try:
        client = _make_fake_client()
        when(client.orders).list("P-MUT", scope=ANY, filters=ANY).thenReturn(
            SimpleNamespace(
                items=[SimpleNamespace(id=1001, number="9001")],
                size=1,
                total=1,
            ),
        ).thenReturn(SimpleNamespace(items=[], size=0, total=0))
        when(time).sleep(ANY).thenReturn(None)

        reg = CleanupRegistry(portfolio_id="P-MUT")
        reg.register(order_id="1001", order_number="9001")
        reg.assert_drained(client, logging.getLogger("test"))

        verify(client.orders, times=2).list("P-MUT", scope=ANY, filters=ANY)
        verify(time, times=1).sleep(ANY)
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


def test_flatten_positions_sells_a_registered_position_present_in_depot() -> None:
    try:
        client = _make_fake_client()
        when(client.positions).get_positions("P-MUT").thenReturn(
            _depot(_position(MERCEDES_BENZ_GETTEX.isin, 1.0)),
        )
        when(client.orders).calculate("P-MUT", ANY).thenReturn(
            SimpleNamespace(order_data=mock()),
        )
        when(client.orders).place("P-MUT", ANY).thenReturn(mock())

        reg = CleanupRegistry(portfolio_id="P-MUT")
        reg.register_open_position(asset=MERCEDES_BENZ_GETTEX)
        reg.flatten_positions(client, logging.getLogger("test"))

        verify(client.orders, times=1).place("P-MUT", ANY)
    finally:
        unstub()


def test_flatten_positions_skips_a_position_absent_from_the_depot() -> None:
    try:
        client = _make_fake_client()
        when(client.positions).get_positions("P-MUT").thenReturn(_depot())

        reg = CleanupRegistry(portfolio_id="P-MUT")
        reg.register_open_position(asset=MERCEDES_BENZ_GETTEX)
        reg.flatten_positions(client, logging.getLogger("test"))

        verify(client.orders, times=0).place(...)
    finally:
        unstub()


def test_flatten_positions_skips_a_zero_unit_position() -> None:
    try:
        client = _make_fake_client()
        when(client.positions).get_positions("P-MUT").thenReturn(
            _depot(_position(MERCEDES_BENZ_GETTEX.isin, 0)),
        )

        reg = CleanupRegistry(portfolio_id="P-MUT")
        reg.register_open_position(asset=MERCEDES_BENZ_GETTEX)
        reg.flatten_positions(client, logging.getLogger("test"))

        verify(client.orders, times=0).place(...)
    finally:
        unstub()


def test_flatten_positions_is_a_noop_when_nothing_was_registered() -> None:
    try:
        client = _make_fake_client()

        reg = CleanupRegistry(portfolio_id="P-MUT")
        reg.flatten_positions(client, logging.getLogger("test"))

        verify(client.positions, times=0).get_positions(...)
    finally:
        unstub()


def test_flatten_positions_logs_and_returns_when_the_depot_lookup_fails(
    caplog: pytest.LogCaptureFixture,
) -> None:
    try:
        client = _make_fake_client()
        when(client.positions).get_positions("P-MUT").thenRaise(RuntimeError("boom"))

        reg = CleanupRegistry(portfolio_id="P-MUT")
        reg.register_open_position(asset=MERCEDES_BENZ_GETTEX)
        with caplog.at_level(logging.ERROR):
            reg.flatten_positions(client, logging.getLogger("cleanup"))

        assert any("boom" in record.message for record in caplog.records)
    finally:
        unstub()


def test_flatten_positions_logs_and_continues_when_the_closing_sell_fails(
    caplog: pytest.LogCaptureFixture,
) -> None:
    try:
        client = _make_fake_client()
        when(client.positions).get_positions("P-MUT").thenReturn(
            _depot(_position(MERCEDES_BENZ_GETTEX.isin, 1.0)),
        )
        when(client.orders).calculate("P-MUT", ANY).thenRaise(RuntimeError("kaboom"))

        reg = CleanupRegistry(portfolio_id="P-MUT")
        reg.register_open_position(asset=MERCEDES_BENZ_GETTEX)
        with caplog.at_level(logging.ERROR):
            reg.flatten_positions(client, logging.getLogger("cleanup"))

        assert any(
            "kaboom" in record.message and MERCEDES_BENZ_GETTEX.isin in record.message
            for record in caplog.records
        )
    finally:
        unstub()
