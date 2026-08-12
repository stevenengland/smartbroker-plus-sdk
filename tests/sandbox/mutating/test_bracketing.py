"""Unit tests for :func:`tests.sandbox.mutating._bracketing.bracket_resting_sell`.

The helper drives a four-step
MARKET-BUY → resting-SELL → cancel → MARKET-SELL cycle, recording the
resting SELL's three corpus responses and registering every placed
order plus the BUY's open-position safety net with the cleanup
registry. The tests cover the happy path and the four failure modes
called out in #418 — BUY-failed, SELL-place-failed, cancel-failed,
closing-MARKET-SELL-failed — and assert the registry interactions
that survive each cut-off so a partial run never leaks budget.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from mockito import (
    ANY,
    InOrder,
    mock,
    verify,
    verifyNoMoreInteractions,
    verifyZeroInteractions,
    when,
)

from smartbroker_plus_sdk import SmartbrokerClient
from smartbroker_plus_sdk.exceptions import SmartbrokerApiError
from ._assets import MERCEDES_BENZ_GETTEX
from ._bracketing import BracketFailure, bracket_resting_sell
from ._cleanup_registry import CleanupRegistry

_PORTFOLIO_ID = "portfolio-id"
_SELL_PAYLOAD = object()
_SELL_ORDER_DATA = object()


def _executed_response() -> Any:
    """Build an ``orders.get`` response whose first item is EXECUTED."""
    return mock({"items": [mock({"status": "EXECUTED"})]})


def _placed_order(*, order_id: str, order_number: str) -> Any:
    """Build a placed-order mock with the two identifiers the bracket reads."""
    return mock({"id": order_id, "number": order_number})


def _calc_result(order_data: Any) -> Any:
    """Build a calculate-result mock whose ``order_data`` feeds ``place``."""
    return mock({"order_data": order_data})


def _resting_sell_descriptor() -> Any:
    """Build a resting-SELL descriptor mock pre-stubbed to return a payload."""
    descriptor = mock(
        {
            "name": "limit_sell_basic",
            "direction": "SELL",
            "units": 1.0,
            "asset": MERCEDES_BENZ_GETTEX,
        }
    )
    when(descriptor).build_order_data(account_lookup=ANY, spot_resolver=ANY).thenReturn(
        _SELL_PAYLOAD
    )
    return descriptor


def _spot_resolver_noop() -> Any:
    """Return a spot resolver that yields a fixed value."""

    def _resolve(_isin: str, _exchange: str, _units: Decimal) -> Decimal:
        return Decimal("100")

    return _resolve


def _account_lookup_noop() -> Any:
    """Return an account-lookup that always resolves to ``None``."""
    return lambda _cls: None


def _stubbed_registry() -> Any:
    """Build a :class:`CleanupRegistry` mock with the tracked methods stubbed.

    Mockito records invocations only for stubbed methods, so
    ``register`` and ``register_open_position`` are stubbed up front
    with permissive matchers. The in-order tracker is wired by the
    caller before the bracket runs.
    """
    registry = mock(CleanupRegistry)
    when(registry).register(order_id=ANY, order_number=ANY).thenReturn(None)
    when(registry).register(order_id=ANY, order_number=ANY, cancellable=ANY).thenReturn(
        None
    )
    when(registry).register_open_position(asset=ANY).thenReturn(None)
    return registry


def _client_with_calculate_chain(
    *,
    buy_calc: Any,
    sell_calc: Any,
    closing_calc: Any,
) -> Any:
    """Build a client mock whose ``calculate`` returns three results in order.

    Sequential ``thenReturn`` unrolls left-to-right across the three
    ``client.orders.calculate`` calls the bracket makes (BUY,
    resting SELL, closing SELL).
    """
    client = mock(
        {"orders": mock(), "order_modifications": mock()},
        spec=SmartbrokerClient,
    )
    when(client.orders).calculate(_PORTFOLIO_ID, ANY).thenReturn(buy_calc).thenReturn(
        sell_calc
    ).thenReturn(closing_calc)
    return client


def _stub_place_chain(client: Any, outcomes: list[Any]) -> None:
    """Stub three sequential ``client.orders.place`` outcomes.

    Each entry is either a placed-order mock to return or an exception
    instance to raise. Order is BUY, resting SELL, closing SELL.
    """
    stub = when(client.orders).place(_PORTFOLIO_ID, ANY)
    for outcome in outcomes:
        if isinstance(outcome, Exception):
            stub = stub.thenRaise(outcome)
        else:
            stub = stub.thenReturn(outcome)


def _stub_get_executed(client: Any) -> None:
    when(client.orders).get(_PORTFOLIO_ID, ANY).thenReturn(_executed_response())


def _stub_cancel_ok(client: Any) -> None:
    when(client.orders).cancel(_PORTFOLIO_ID, ANY).thenReturn(None)


def _stub_modify_ok(client: Any) -> None:
    props = mock({"order_data": mock({"is_modifiable": True})})
    when(client.order_modifications).get_modification_properties(
        portfolio_id=ANY, order_id=ANY
    ).thenReturn(props)


def test_happy_path_runs_full_cycle_and_registers_every_leg() -> None:
    buy_order = _placed_order(order_id="buy-1", order_number="buy-num")
    sell_order = _placed_order(order_id="sell-1", order_number="sell-num")
    closing_order = _placed_order(order_id="close-1", order_number="close-num")
    client = _client_with_calculate_chain(
        buy_calc=_calc_result(object()),
        sell_calc=_calc_result(_SELL_ORDER_DATA),
        closing_calc=_calc_result(object()),
    )
    _stub_place_chain(client, [buy_order, sell_order, closing_order])
    _stub_get_executed(client)
    _stub_cancel_ok(client)
    _stub_modify_ok(client)
    descriptor = _resting_sell_descriptor()
    registry = _stubbed_registry()
    in_order = InOrder(registry)

    result = bracket_resting_sell(
        client,
        _PORTFOLIO_ID,
        descriptor,
        registry,
        spot_resolver=_spot_resolver_noop(),
        account_lookup=_account_lookup_noop(),
    )

    assert result is None
    in_order.verify(registry).register(
        order_id="buy-1", order_number="buy-num", cancellable=False
    )
    in_order.verify(registry).register_open_position(asset=MERCEDES_BENZ_GETTEX)
    in_order.verify(registry).register(order_id="sell-1", order_number="sell-num")
    in_order.verify(registry).register(
        order_id="close-1", order_number="close-num", cancellable=False
    )
    verifyNoMoreInteractions(registry)
    verify(client.order_modifications).get_modification_properties(
        portfolio_id=_PORTFOLIO_ID, order_id="sell-1"
    )


def test_buy_failed_returns_bracket_failure_and_leaves_registry_untouched() -> None:
    buy_err = SmartbrokerApiError("BUY rejected at calculate")
    client = mock(
        {"orders": mock(), "order_modifications": mock()},
        spec=SmartbrokerClient,
    )
    when(client.orders).calculate(_PORTFOLIO_ID, ANY).thenRaise(buy_err)
    descriptor = _resting_sell_descriptor()
    registry = _stubbed_registry()

    result = bracket_resting_sell(
        client,
        _PORTFOLIO_ID,
        descriptor,
        registry,
        spot_resolver=_spot_resolver_noop(),
        account_lookup=_account_lookup_noop(),
    )

    assert isinstance(result, BracketFailure)
    assert result.stage == "buy"
    assert result.exc is buy_err
    verifyZeroInteractions(registry)


def test_place_failed_returns_bracket_failure_after_buy_registered() -> None:
    buy_order = _placed_order(order_id="buy-1", order_number="buy-num")
    place_err = SmartbrokerApiError("SELL place rejected")
    client = _client_with_calculate_chain(
        buy_calc=_calc_result(object()),
        sell_calc=_calc_result(_SELL_ORDER_DATA),
        closing_calc=_calc_result(object()),
    )
    _stub_place_chain(client, [buy_order, place_err])
    _stub_get_executed(client)
    descriptor = _resting_sell_descriptor()
    registry = _stubbed_registry()
    in_order = InOrder(registry)

    result = bracket_resting_sell(
        client,
        _PORTFOLIO_ID,
        descriptor,
        registry,
        spot_resolver=_spot_resolver_noop(),
        account_lookup=_account_lookup_noop(),
    )

    assert isinstance(result, BracketFailure)
    assert result.stage == "place"
    assert result.exc is place_err
    in_order.verify(registry).register(
        order_id="buy-1", order_number="buy-num", cancellable=False
    )
    in_order.verify(registry).register_open_position(asset=MERCEDES_BENZ_GETTEX)
    verifyNoMoreInteractions(registry)


def test_cancel_failed_returns_bracket_failure_after_sell_registered() -> None:
    buy_order = _placed_order(order_id="buy-1", order_number="buy-num")
    sell_order = _placed_order(order_id="sell-1", order_number="sell-num")
    cancel_err = SmartbrokerApiError("cancel rejected")
    client = _client_with_calculate_chain(
        buy_calc=_calc_result(object()),
        sell_calc=_calc_result(_SELL_ORDER_DATA),
        closing_calc=_calc_result(object()),
    )
    _stub_place_chain(client, [buy_order, sell_order])
    _stub_get_executed(client)
    _stub_modify_ok(client)
    when(client.orders).cancel(_PORTFOLIO_ID, ANY).thenRaise(cancel_err)
    descriptor = _resting_sell_descriptor()
    registry = _stubbed_registry()
    in_order = InOrder(registry)

    result = bracket_resting_sell(
        client,
        _PORTFOLIO_ID,
        descriptor,
        registry,
        spot_resolver=_spot_resolver_noop(),
        account_lookup=_account_lookup_noop(),
    )

    assert isinstance(result, BracketFailure)
    assert result.stage == "cancel"
    assert result.exc is cancel_err
    in_order.verify(registry).register(
        order_id="buy-1", order_number="buy-num", cancellable=False
    )
    in_order.verify(registry).register_open_position(asset=MERCEDES_BENZ_GETTEX)
    in_order.verify(registry).register(order_id="sell-1", order_number="sell-num")
    verifyNoMoreInteractions(registry)


def test_modify_failure_runs_cancel_before_surfacing() -> None:
    """A non-fatal ``get_modification_properties`` failure surfaces only
    after the resting SELL is cancelled.

    The branch matters for budget safety: modification-properties is
    best-effort, but the SELL's reservation must release on every
    code path. A regression that short-circuits on the modify error
    would leak a reservation per failed bracket.
    """
    buy_order = _placed_order(order_id="buy-1", order_number="buy-num")
    sell_order = _placed_order(order_id="sell-1", order_number="sell-num")
    closing_order = _placed_order(order_id="close-1", order_number="close-num")
    modify_err = SmartbrokerApiError("modification-properties 500")
    client = _client_with_calculate_chain(
        buy_calc=_calc_result(object()),
        sell_calc=_calc_result(_SELL_ORDER_DATA),
        closing_calc=_calc_result(object()),
    )
    _stub_place_chain(client, [buy_order, sell_order, closing_order])
    _stub_get_executed(client)
    _stub_cancel_ok(client)
    when(client.order_modifications).get_modification_properties(
        portfolio_id=ANY, order_id=ANY
    ).thenRaise(modify_err)
    descriptor = _resting_sell_descriptor()
    registry = _stubbed_registry()

    result = bracket_resting_sell(
        client,
        _PORTFOLIO_ID,
        descriptor,
        registry,
        spot_resolver=_spot_resolver_noop(),
        account_lookup=_account_lookup_noop(),
    )

    assert isinstance(result, BracketFailure)
    assert result.stage == "modify"
    assert result.exc is modify_err
    # Cancel ran on the resting SELL's number despite the modify failure.
    verify(client.orders).cancel(_PORTFOLIO_ID, "sell-num")
    # Only BUY + resting SELL were placed; the closing MARKET SELL must
    # not run on a modify failure — the bracket surfaces the failure
    # instead of flattening.
    verify(client.orders, times=2).place(_PORTFOLIO_ID, ANY)


def test_closing_sell_failed_returns_bracket_failure_after_sell_registered() -> None:
    buy_order = _placed_order(order_id="buy-1", order_number="buy-num")
    sell_order = _placed_order(order_id="sell-1", order_number="sell-num")
    closing_err = SmartbrokerApiError("closing SELL rejected")
    client = _client_with_calculate_chain(
        buy_calc=_calc_result(object()),
        sell_calc=_calc_result(_SELL_ORDER_DATA),
        closing_calc=_calc_result(object()),
    )
    _stub_place_chain(client, [buy_order, sell_order, closing_err])
    _stub_get_executed(client)
    _stub_cancel_ok(client)
    _stub_modify_ok(client)
    descriptor = _resting_sell_descriptor()
    registry = _stubbed_registry()
    in_order = InOrder(registry)

    result = bracket_resting_sell(
        client,
        _PORTFOLIO_ID,
        descriptor,
        registry,
        spot_resolver=_spot_resolver_noop(),
        account_lookup=_account_lookup_noop(),
    )

    assert isinstance(result, BracketFailure)
    assert result.stage == "closing-sell"
    assert result.exc is closing_err
    in_order.verify(registry).register(
        order_id="buy-1", order_number="buy-num", cancellable=False
    )
    in_order.verify(registry).register_open_position(asset=MERCEDES_BENZ_GETTEX)
    in_order.verify(registry).register(order_id="sell-1", order_number="sell-num")
    verifyNoMoreInteractions(registry)
