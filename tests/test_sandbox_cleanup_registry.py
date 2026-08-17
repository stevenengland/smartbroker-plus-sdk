from __future__ import annotations

import logging
import time
from types import SimpleNamespace

import pytest
from mockito import ANY, captor, mock, unstub, verify, when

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


def _open_sell(isin: str, units: float) -> SimpleNamespace:
    """An open SELL order reserving ``units`` of ``isin``."""
    return SimpleNamespace(
        id=4242,
        number="4242",
        isin=isin,
        units=units,
        direction=SimpleNamespace(value="SELL"),
    )


def _stub_open_pages(client: SimpleNamespace, *pages: list[object]) -> None:
    """Stub ``orders.list`` to serve ``pages`` in order, cycling per re-list.

    ``assert_drained`` re-lists from page one on every drain attempt, so
    the page sequence is repeated often enough to answer each attempt
    identically.
    """
    total = sum(len(page) for page in pages)
    stub = when(client.orders).list("P-MUT", scope=ANY, filters=ANY)
    for page in list(pages) * (_DRAIN_POLL_MAX + 1):
        stub = stub.thenReturn(
            SimpleNamespace(items=list(page), size=len(page), total=total),
        )


def _stub_flatten(
    client: SimpleNamespace,
    *,
    held: float,
    open_orders: list[object],
) -> None:
    """Stub the depot, the open-orders listing, and the closing SELL legs."""
    when(client.positions).get_positions("P-MUT").thenReturn(
        _depot(_position(MERCEDES_BENZ_GETTEX.isin, held)),
    )
    _stub_open_pages(client, open_orders)
    when(client.orders).calculate("P-MUT", ANY).thenReturn(
        SimpleNamespace(order_data=mock()),
    )
    when(client.orders).place("P-MUT", ANY).thenReturn(mock())


def _flattened_units(client: SimpleNamespace) -> float:
    """Return the units the single closing SELL was calculated for."""
    placed = captor()
    verify(client.orders, times=1).calculate("P-MUT", placed)
    return placed.value.units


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


def test_cancel_all_cancels_a_filling_model_order_too() -> None:
    """A filling model's order is cancelled like any other.

    MARKET and QUOTE orders settle on placement *while the venue is
    open*. On a closed venue they rest instead, and a registry that
    skips them because they "should" have filled strands them. The 404
    an already-settled order answers is tolerated, so cancelling
    unconditionally costs one request and closes that hole.
    """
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


def test_assert_drained_recancels_a_still_open_order_before_raising() -> None:
    """A still-listed order gets another DELETE, addressed by its number.

    ``cancel_all``'s single attempt can fail in flight. The drain check
    is the last place that can recover it, so each re-check re-issues
    the cancel rather than only re-listing.
    """
    try:
        client = _make_fake_client()
        _stub_open_pages(client, [SimpleNamespace(id=1001, number="9001")])
        when(client.orders).cancel("P-MUT", "9001").thenReturn(None)
        when(time).sleep(ANY).thenReturn(None)

        reg = CleanupRegistry(portfolio_id="P-MUT")
        reg.register(order_id="1001", order_number="9001")
        with pytest.raises(AssertionError, match="1001"):
            reg.assert_drained(client, logging.getLogger("test"))

        verify(client.orders, times=_DRAIN_POLL_MAX - 1).cancel("P-MUT", "9001")
    finally:
        unstub()


def test_assert_drained_recancel_survives_an_order_without_a_number() -> None:
    """A listing entry carrying no number is re-checked, never re-cancelled.

    The cancel endpoint addresses an order by number; an entry that has
    none cannot be addressed, and must not crash the drain check that
    is about to report it as a leak.
    """
    try:
        client = _make_fake_client()
        _stub_open_pages(client, [SimpleNamespace(id=1001, number=None)])
        when(time).sleep(ANY).thenReturn(None)

        reg = CleanupRegistry(portfolio_id="P-MUT")
        reg.register(order_id="1001", order_number="9001")
        with pytest.raises(AssertionError, match="1001"):
            reg.assert_drained(client, logging.getLogger("test"))

        verify(client.orders, times=0).cancel("P-MUT", ANY)
    finally:
        unstub()


def test_assert_drained_finds_a_leak_beyond_the_first_page() -> None:
    """The open-orders listing pages at 20; a leak can sit past page one.

    A tier that accumulates open orders would otherwise report drained
    while the leaked order hides on a later page.
    """
    try:
        client = _make_fake_client()
        _stub_open_pages(
            client,
            [SimpleNamespace(id=7000 + n, number=str(9000 + n)) for n in range(20)],
            [SimpleNamespace(id=1001, number="9001")],
        )
        when(time).sleep(ANY).thenReturn(None)

        reg = CleanupRegistry(portfolio_id="P-MUT")
        reg.register(order_id="1001", order_number="9001")
        with pytest.raises(AssertionError, match="1001"):
            reg.assert_drained(client, logging.getLogger("test"))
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
        _stub_open_pages(client, [])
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


def test_flatten_positions_sells_only_the_units_no_open_sell_reserves() -> None:
    """A resting SELL reserves its units; selling the full holding fails.

    The vendor rejects the whole order with "exceeds available units"
    when the depot quantity includes units another open SELL already
    reserves, so the flatten must net them out first.
    """
    try:
        client = _make_fake_client()
        _stub_flatten(
            client,
            held=3.0,
            open_orders=[_open_sell(MERCEDES_BENZ_GETTEX.isin, 1.0)],
        )

        reg = CleanupRegistry(portfolio_id="P-MUT")
        reg.register_open_position(asset=MERCEDES_BENZ_GETTEX)
        reg.flatten_positions(client, logging.getLogger("test"))

        assert _flattened_units(client) == pytest.approx(2.0)
    finally:
        unstub()


def test_flatten_positions_skips_a_position_fully_reserved_by_open_sells(
    caplog: pytest.LogCaptureFixture,
) -> None:
    try:
        client = _make_fake_client()
        when(client.positions).get_positions("P-MUT").thenReturn(
            _depot(_position(MERCEDES_BENZ_GETTEX.isin, 1.0)),
        )
        _stub_open_pages(client, [_open_sell(MERCEDES_BENZ_GETTEX.isin, 1.0)])

        reg = CleanupRegistry(portfolio_id="P-MUT")
        reg.register_open_position(asset=MERCEDES_BENZ_GETTEX)
        with caplog.at_level(logging.WARNING):
            reg.flatten_positions(client, logging.getLogger("cleanup"))

        verify(client.orders, times=0).place(...)
        assert any(
            MERCEDES_BENZ_GETTEX.isin in record.message for record in caplog.records
        )
    finally:
        unstub()


def test_flatten_positions_ignores_a_buy_order_when_netting_reservations() -> None:
    """Only SELL orders reserve depot units; an open BUY reserves cash."""
    try:
        client = _make_fake_client()
        buy = _open_sell(MERCEDES_BENZ_GETTEX.isin, 1.0)
        buy.direction = SimpleNamespace(value="BUY")
        _stub_flatten(client, held=1.0, open_orders=[buy])

        reg = CleanupRegistry(portfolio_id="P-MUT")
        reg.register_open_position(asset=MERCEDES_BENZ_GETTEX)
        reg.flatten_positions(client, logging.getLogger("test"))

        assert _flattened_units(client) == pytest.approx(1.0)
    finally:
        unstub()


def test_flatten_positions_skips_a_position_absent_from_the_depot() -> None:
    try:
        client = _make_fake_client()
        when(client.positions).get_positions("P-MUT").thenReturn(_depot())
        _stub_open_pages(client, [])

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
        _stub_open_pages(client, [])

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
        _stub_open_pages(client, [])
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
