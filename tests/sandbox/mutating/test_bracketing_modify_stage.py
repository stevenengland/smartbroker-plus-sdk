# test_bracketing_modify_stage.py

"""Unit tests for the resting-SELL bracket's modify stage.

The modify stage runs between the SELL place and the cancel: the
bracket invokes ``calculate_modification``, ``modify_order``, then
``get_modification_history`` when the descriptor's
``build_modification`` returns a non-``None`` ``ModificationRequest``.
Coverage is mockito-driven against a fake descriptor + fake client;
no sandbox HTTP. The tests assert, in order:

* the calculate/modify pair fires (in order) when the descriptor
  returns a modification request;
* the modification-history GET fires after ``modify_order`` and
  before cancel, addressing the SELL's number;
* the whole stage — including the history GET — is skipped when the
  descriptor returns ``None``;
* a modify-stage exception (from any of the three endpoints) folds
  into the existing ``BracketFailure(stage="modify", ...)`` channel
  and never blocks cancel + closing-SELL;
* the bracket never mints a fresh 2FA token between place and modify
  — it relies on the SDK's transparent 2FA cache.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from mockito import (
    ANY,
    InOrder,
    mock,
    verify,
    verifyZeroInteractions,
    when,
)

from smartbroker_plus_sdk import SmartbrokerClient
from smartbroker_plus_sdk import TwoFactorClient
from smartbroker_plus_sdk.exceptions import SmartbrokerApiError
from ._assets import MERCEDES_BENZ_GETTEX
from ._bracketing import BracketFailure, bracket_resting_sell
from ._cleanup_registry import CleanupRegistry

_PORTFOLIO_ID = "portfolio-id"
_SELL_PAYLOAD = object()
_SELL_ORDER_DATA = object()


def _modification_request_sentinel() -> Any:
    """Build a descriptor-returned modification request stand-in.

    Stubs the attributes the bracket reads when projecting onto the
    calculate-modification wire shape and re-assembling the final
    ``modify_order`` request. The bracket uses ``model_construct`` to
    bypass Pydantic validation, so mockito mocks pass through.
    """
    modification_values = mock(
        {
            "model": None,
            "limit": None,
            "stop_limit": None,
            "trailing_stop": None,
            "trailing_stop_type": None,
            "validity_type": None,
            "validity_date_time": None,
        }
    )
    return mock(
        {
            "order_data": mock(),
            "modification_values": modification_values,
            "calculated": mock(),
        }
    )


def _calculate_modification_response() -> Any:
    """Build a calculate-modification response with a mock ``modification_values``."""
    return mock({"modification_values": mock()})


def _executed_response() -> Any:
    return mock({"items": [mock({"status": "EXECUTED"})]})


def _placed_order(*, order_id: str, order_number: str) -> Any:
    return mock({"id": order_id, "number": order_number})


def _calc_result(order_data: Any) -> Any:
    return mock({"order_data": order_data})


def _resting_sell_descriptor(*, modification_request: Any = None) -> Any:
    """Build a resting-SELL descriptor mock.

    Args:
        modification_request: Value returned by ``build_modification``.
            ``None`` exercises the skip path; a sentinel exercises the
            calculate-modification + modify-order pair.
    """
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
    when(descriptor).build_modification(
        modification_properties=ANY, calculated_values=ANY
    ).thenReturn(modification_request)
    return descriptor


def _spot_resolver_noop() -> Any:
    def _resolve(_isin: str, _exchange: str, _units: Decimal) -> Decimal:
        return Decimal("100")

    return _resolve


def _account_lookup_noop() -> Any:
    return lambda _cls: None


def _stubbed_registry() -> Any:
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
    client = mock(
        {"orders": mock(), "order_modifications": mock()},
        spec=SmartbrokerClient,
    )
    when(client.orders).calculate(_PORTFOLIO_ID, ANY).thenReturn(buy_calc).thenReturn(
        sell_calc
    ).thenReturn(closing_calc)
    return client


def _stub_place_chain(client: Any, outcomes: list[Any]) -> None:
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


def _stub_get_modification_properties_ok(client: Any) -> None:
    props = mock({"order_data": mock({"is_modifiable": True})})
    when(client.order_modifications).get_modification_properties(
        portfolio_id=ANY, order_id=ANY
    ).thenReturn(props)


def _stub_calculate_modification_ok(client: Any) -> None:
    when(client.order_modifications).calculate_modification(ANY, ANY, ANY).thenReturn(
        _calculate_modification_response()
    )


def _stub_modify_order_ok(client: Any) -> None:
    when(client.order_modifications).modify_order(ANY, ANY, ANY).thenReturn(mock())


def _stub_get_modification_history_ok(client: Any) -> None:
    when(client.order_modifications).get_modification_history(ANY, ANY).thenReturn(
        mock()
    )


def _standard_modify_leg_stubs(client: Any) -> None:
    _stub_get_modification_properties_ok(client)
    _stub_calculate_modification_ok(client)
    _stub_modify_order_ok(client)
    _stub_get_modification_history_ok(client)


def test_modify_stage_invokes_calculate_then_modify_in_order() -> None:
    """When the descriptor returns a modification request, the bracket
    invokes ``calculate_modification`` then ``modify_order`` against the
    SELL's order id, both before cancel.
    """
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
    _standard_modify_leg_stubs(client)
    descriptor = _resting_sell_descriptor(
        modification_request=_modification_request_sentinel()
    )
    registry = _stubbed_registry()

    modify_order_in_order = InOrder(client.order_modifications)

    result = bracket_resting_sell(
        client,
        _PORTFOLIO_ID,
        descriptor,
        registry,
        spot_resolver=_spot_resolver_noop(),
        account_lookup=_account_lookup_noop(),
    )

    assert result is None
    modify_order_in_order.verify(
        client.order_modifications
    ).get_modification_properties(portfolio_id=_PORTFOLIO_ID, order_id="sell-1")
    modify_order_in_order.verify(client.order_modifications).calculate_modification(
        _PORTFOLIO_ID, "sell-1", ANY
    )
    modify_order_in_order.verify(client.order_modifications).modify_order(
        _PORTFOLIO_ID, "sell-1", ANY
    )
    verify(client.orders).cancel(_PORTFOLIO_ID, "sell-num")


def test_modification_history_fetched_after_modify_before_cancel() -> None:
    """After a successful ``modify_order``, the bracket fetches the
    SELL's modification history — addressed by its number — before the
    cancel releases the reservation.
    """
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
    _standard_modify_leg_stubs(client)
    descriptor = _resting_sell_descriptor(
        modification_request=_modification_request_sentinel()
    )
    registry = _stubbed_registry()

    in_order = InOrder(client.order_modifications)

    result = bracket_resting_sell(
        client,
        _PORTFOLIO_ID,
        descriptor,
        registry,
        spot_resolver=_spot_resolver_noop(),
        account_lookup=_account_lookup_noop(),
    )

    assert result is None
    in_order.verify(client.order_modifications).get_modification_properties(
        portfolio_id=_PORTFOLIO_ID, order_id="sell-1"
    )
    in_order.verify(client.order_modifications).calculate_modification(
        _PORTFOLIO_ID, "sell-1", ANY
    )
    in_order.verify(client.order_modifications).modify_order(
        _PORTFOLIO_ID, "sell-1", ANY
    )
    in_order.verify(client.order_modifications).get_modification_history(
        _PORTFOLIO_ID, "sell-num"
    )
    verify(client.orders).cancel(_PORTFOLIO_ID, "sell-num")


def test_descriptor_returning_none_skips_modify_stage() -> None:
    """A ``None`` return from ``build_modification`` skips both modify
    endpoints; the bracket still cancels and flattens.
    """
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
    _stub_get_modification_properties_ok(client)
    descriptor = _resting_sell_descriptor(modification_request=None)
    registry = _stubbed_registry()

    result = bracket_resting_sell(
        client,
        _PORTFOLIO_ID,
        descriptor,
        registry,
        spot_resolver=_spot_resolver_noop(),
        account_lookup=_account_lookup_noop(),
    )

    assert result is None
    verify(client.order_modifications, times=0).calculate_modification(ANY, ANY, ANY)
    verify(client.order_modifications, times=0).modify_order(ANY, ANY, ANY)
    verify(client.order_modifications, times=0).get_modification_history(ANY, ANY)
    verify(client.orders).cancel(_PORTFOLIO_ID, "sell-num")


def test_calculate_modification_failure_routes_to_modify_failure_after_cancel() -> None:
    """A ``calculate_modification`` exception folds into
    ``BracketFailure(stage="modify", ...)`` and surfaces only after
    cancel runs — budget safety.
    """
    buy_order = _placed_order(order_id="buy-1", order_number="buy-num")
    sell_order = _placed_order(order_id="sell-1", order_number="sell-num")
    closing_order = _placed_order(order_id="close-1", order_number="close-num")
    calc_err = SmartbrokerApiError("calculate-modification 500")
    client = _client_with_calculate_chain(
        buy_calc=_calc_result(object()),
        sell_calc=_calc_result(_SELL_ORDER_DATA),
        closing_calc=_calc_result(object()),
    )
    _stub_place_chain(client, [buy_order, sell_order, closing_order])
    _stub_get_executed(client)
    _stub_cancel_ok(client)
    _stub_get_modification_properties_ok(client)
    when(client.order_modifications).calculate_modification(ANY, ANY, ANY).thenRaise(
        calc_err
    )
    descriptor = _resting_sell_descriptor(
        modification_request=_modification_request_sentinel()
    )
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
    assert result.exc is calc_err
    verify(client.orders).cancel(_PORTFOLIO_ID, "sell-num")
    verify(client.order_modifications, times=0).modify_order(ANY, ANY, ANY)


def test_modify_order_failure_routes_to_modify_failure_after_cancel() -> None:
    """A ``modify_order`` exception folds into
    ``BracketFailure(stage="modify", ...)`` and surfaces only after
    cancel runs — budget safety.
    """
    buy_order = _placed_order(order_id="buy-1", order_number="buy-num")
    sell_order = _placed_order(order_id="sell-1", order_number="sell-num")
    closing_order = _placed_order(order_id="close-1", order_number="close-num")
    modify_err = SmartbrokerApiError("modify-order 500")
    client = _client_with_calculate_chain(
        buy_calc=_calc_result(object()),
        sell_calc=_calc_result(_SELL_ORDER_DATA),
        closing_calc=_calc_result(object()),
    )
    _stub_place_chain(client, [buy_order, sell_order, closing_order])
    _stub_get_executed(client)
    _stub_cancel_ok(client)
    _stub_get_modification_properties_ok(client)
    _stub_calculate_modification_ok(client)
    when(client.order_modifications).modify_order(ANY, ANY, ANY).thenRaise(modify_err)
    descriptor = _resting_sell_descriptor(
        modification_request=_modification_request_sentinel()
    )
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
    verify(client.orders).cancel(_PORTFOLIO_ID, "sell-num")


def test_modification_history_failure_routes_to_modify_failure_after_cancel() -> None:
    """A ``get_modification_history`` exception folds into
    ``BracketFailure(stage="modify", ...)`` and surfaces only after
    cancel runs; the preceding ``modify_order`` still completed.
    """
    buy_order = _placed_order(order_id="buy-1", order_number="buy-num")
    sell_order = _placed_order(order_id="sell-1", order_number="sell-num")
    closing_order = _placed_order(order_id="close-1", order_number="close-num")
    history_err = SmartbrokerApiError("modification-history 500")
    client = _client_with_calculate_chain(
        buy_calc=_calc_result(object()),
        sell_calc=_calc_result(_SELL_ORDER_DATA),
        closing_calc=_calc_result(object()),
    )
    _stub_place_chain(client, [buy_order, sell_order, closing_order])
    _stub_get_executed(client)
    _stub_cancel_ok(client)
    _stub_get_modification_properties_ok(client)
    _stub_calculate_modification_ok(client)
    _stub_modify_order_ok(client)
    when(client.order_modifications).get_modification_history(ANY, ANY).thenRaise(
        history_err
    )
    descriptor = _resting_sell_descriptor(
        modification_request=_modification_request_sentinel()
    )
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
    assert result.exc is history_err
    verify(client.order_modifications, times=1).modify_order(
        _PORTFOLIO_ID, "sell-1", ANY
    )
    verify(client.orders).cancel(_PORTFOLIO_ID, "sell-num")


def test_modify_stage_does_not_mint_fresh_two_factor_token() -> None:
    """The bracket itself never touches ``TwoFactorClient`` between
    place and modify; 2FA reuse is delegated to the SDK's transparent
    token cache inside the HTTP transport. Exposing the 2FA client as
    a sentinel on the ``SmartbrokerClient`` mock and asserting zero
    interactions across the full cycle pins that contract: a future
    refactor that wires bracket code into ``client.two_factor.*`` would
    flip this red.
    """
    buy_order = _placed_order(order_id="buy-1", order_number="buy-num")
    sell_order = _placed_order(order_id="sell-1", order_number="sell-num")
    closing_order = _placed_order(order_id="close-1", order_number="close-num")
    tfa_sentinel = mock(TwoFactorClient)
    client = mock(
        {
            "orders": mock(),
            "order_modifications": mock(),
            "two_factor": tfa_sentinel,
        },
        spec=SmartbrokerClient,
    )
    when(client.orders).calculate(_PORTFOLIO_ID, ANY).thenReturn(
        _calc_result(object())
    ).thenReturn(_calc_result(_SELL_ORDER_DATA)).thenReturn(_calc_result(object()))
    _stub_place_chain(client, [buy_order, sell_order, closing_order])
    _stub_get_executed(client)
    _stub_cancel_ok(client)
    _standard_modify_leg_stubs(client)
    descriptor = _resting_sell_descriptor(
        modification_request=_modification_request_sentinel()
    )
    registry = _stubbed_registry()

    result = bracket_resting_sell(
        client,
        _PORTFOLIO_ID,
        descriptor,
        registry,
        spot_resolver=_spot_resolver_noop(),
        account_lookup=_account_lookup_noop(),
    )

    assert result is None
    verifyZeroInteractions(tfa_sentinel)
    verify(client.orders, times=3).place(_PORTFOLIO_ID, ANY)
    verify(client.order_modifications, times=1).modify_order(
        _PORTFOLIO_ID, "sell-1", ANY
    )
