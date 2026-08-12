# test_round_trip_retry.py

"""Unit tests for ``place_market``'s transient-balance retry.

A flatten SELL placed right after the resting SELL's cancel can race
the reservation release (or a closing SELL can race the opening BUY's
settlement) and be rejected with ``InsufficientBalanceError`` even
though the units are about to free up. ``place_market`` retries the
calculate+place a bounded number of times. Coverage is mockito-driven
against a fake client; no sandbox HTTP and no real sleeps. The tests
assert:

* a transient ``InsufficientBalanceError`` is retried and the place
  then succeeds and registers exactly once;
* a balance error that never clears propagates after exactly
  ``_PLACE_RETRY_MAX`` attempts, having registered nothing;
* a non-balance API error is not retried — it surfaces immediately.
"""

from __future__ import annotations

import time
from typing import Any

import pytest
from mockito import ANY, mock, verify, when

from smartbroker_plus_sdk import SmartbrokerClient
from smartbroker_plus_sdk.exceptions import (
    InsufficientBalanceError,
    SmartbrokerApiError,
)
from ._assets import MERCEDES_BENZ_GETTEX
from ._cleanup_registry import CleanupRegistry
from ._round_trip import _PLACE_RETRY_MAX, place_market

_PORTFOLIO_ID = "portfolio-id"


def _placed_order(*, order_id: str, order_number: str) -> Any:
    return mock({"id": order_id, "number": order_number})


def _calc_result() -> Any:
    return mock({"order_data": object()})


def _client() -> Any:
    client = mock({"orders": mock()}, spec=SmartbrokerClient)
    when(client.orders).calculate(_PORTFOLIO_ID, ANY).thenReturn(_calc_result())
    return client


def _stubbed_registry() -> Any:
    registry = mock(CleanupRegistry)
    when(registry).register(order_id=ANY, order_number=ANY).thenReturn(None)
    when(registry).register(order_id=ANY, order_number=ANY, cancellable=ANY).thenReturn(
        None
    )
    return registry


def _flatten(client: Any, registry: Any) -> Any:
    return place_market(
        client,
        _PORTFOLIO_ID,
        registry,
        asset=MERCEDES_BENZ_GETTEX,
        direction="SELL",
        units=1.0,
        account_lookup=lambda _cls: None,
    )


def test_place_retries_after_transient_insufficient_balance() -> None:
    """A single transient balance rejection is retried and the place
    then succeeds, registering the order exactly once.
    """
    client = _client()
    order = _placed_order(order_id="close-1", order_number="close-num")
    when(client.orders).place(_PORTFOLIO_ID, ANY).thenRaise(
        InsufficientBalanceError("Kein ausreichender Bestand im Depot")
    ).thenReturn(order)
    registry = _stubbed_registry()
    when(time).sleep(ANY).thenReturn(None)

    result = _flatten(client, registry)

    assert result is order
    verify(client.orders, times=2).place(_PORTFOLIO_ID, ANY)
    verify(time, times=1).sleep(ANY)
    verify(registry, times=1).register(
        order_id="close-1", order_number="close-num", cancellable=False
    )


def test_place_gives_up_after_max_retries() -> None:
    """A balance error that never clears propagates after exactly
    ``_PLACE_RETRY_MAX`` attempts, with no order registered.
    """
    client = _client()
    persistent = InsufficientBalanceError("Kein ausreichender Bestand im Depot")
    when(client.orders).place(_PORTFOLIO_ID, ANY).thenRaise(persistent)
    registry = _stubbed_registry()
    when(time).sleep(ANY).thenReturn(None)

    with pytest.raises(InsufficientBalanceError) as exc_info:
        _flatten(client, registry)

    assert exc_info.value is persistent
    verify(client.orders, times=_PLACE_RETRY_MAX).place(_PORTFOLIO_ID, ANY)
    verify(time, times=_PLACE_RETRY_MAX - 1).sleep(ANY)
    verify(registry, times=0).register(order_id=ANY, order_number=ANY, cancellable=ANY)


def test_place_does_not_retry_other_api_errors() -> None:
    """A non-balance API error surfaces immediately — it is not a
    reservation-release race, so no retry.
    """
    client = _client()
    other = SmartbrokerApiError("place 500")
    when(client.orders).place(_PORTFOLIO_ID, ANY).thenRaise(other)
    registry = _stubbed_registry()
    when(time).sleep(ANY).thenReturn(None)

    with pytest.raises(SmartbrokerApiError) as exc_info:
        _flatten(client, registry)

    assert exc_info.value is other
    verify(client.orders, times=1).place(_PORTFOLIO_ID, ANY)
    verify(time, times=0).sleep(ANY)
    verify(registry, times=0).register(order_id=ANY, order_number=ANY, cancellable=ANY)
