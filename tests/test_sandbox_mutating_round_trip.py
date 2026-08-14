"""Unit coverage for the mutating tier's round-trip legs.

The tier is opt-in and costs real budget, so the property that keeps it
net-zero — every leg of a round trip trading the size its descriptor
declared — is pinned here against stubbed clients rather than against
the sandbox. These drive the production helpers themselves; a test that
rebuilt the closing leg's payload would stay green if the helpers
stopped forwarding the size.
"""

from __future__ import annotations

import logging
from decimal import Decimal
from types import SimpleNamespace
from typing import Any, cast

import pytest
from mockito import ANY, mock, unstub, when

from smartbroker_plus_sdk import ProblemDetail, SmartbrokerClient
from smartbroker_plus_sdk.exceptions import ValidationError

from tests.sandbox._guards import (  # private-import-allow: test-suite-internal helper
    AboveSpot,
)
from tests.sandbox.mutating._assets import (  # private-import-allow: test-suite-internal helper
    MERCEDES_BENZ_GETTEX,
)
from tests.sandbox.mutating._cleanup_registry import (  # private-import-allow: test-suite-internal helper
    CleanupRegistry,
)
from tests.sandbox.mutating._bracketing import (  # private-import-allow: test-suite-internal helper
    bracket_resting_sell,
)
from tests.sandbox.mutating._descriptors import (  # private-import-allow: test-suite-internal helper
    LimitDescriptor,
    MarketDescriptor,
)
from tests.sandbox.mutating._round_trip import (  # private-import-allow: test-suite-internal helper
    PLACE_RETRY_MAX,
    close_filling_buy,
    submit_with_retry,
)
from tests.sandbox.mutating._run_nudge import (  # private-import-allow: test-suite-internal helper
    stamp_descriptor,
)


class _PlacedPayloads:
    """Records the payload of every order a stubbed client places."""

    def __init__(self) -> None:
        self.units: list[float] = []

    def calculate(self, _portfolio_id: str, payload: Any) -> Any:
        self.units.append(payload.units)
        return SimpleNamespace(order_data=payload)

    def place(self, _portfolio_id: str, order_data: Any) -> Any:
        return SimpleNamespace(id="1", number="N1", units=order_data.units)


def _stub_client(placed: _PlacedPayloads) -> SimpleNamespace:
    """A client whose orders calculate, place, and settle immediately."""
    orders = mock()
    when(orders).calculate(ANY, ANY).thenAnswer(placed.calculate)
    when(orders).place(ANY, ANY).thenAnswer(placed.place)
    when(orders).get(ANY, ANY).thenReturn(
        SimpleNamespace(items=[SimpleNamespace(status="EXECUTED")]),
    )
    return SimpleNamespace(orders=orders)


def _stub_resting_leg(client: SimpleNamespace) -> None:
    """Let the resting SELL cancel, and report nothing worth modifying.

    A descriptor whose modification request comes back ``None`` skips
    the modify stage, which leaves the bracket's three trading legs as
    the only calls the stub has to answer.
    """
    when(client.orders).cancel(ANY, ANY).thenReturn(None)
    modifications = mock()
    when(modifications).get_modification_properties(
        portfolio_id=ANY,
        order_id=ANY,
    ).thenReturn(
        SimpleNamespace(
            order_data=SimpleNamespace(is_modifiable=True),
            current_values=SimpleNamespace(limit=None),
        ),
    )
    client.order_modifications = modifications


def _limit_sell(units: float = 1.0) -> LimitDescriptor:
    return LimitDescriptor(
        name="limit_sell_basic",
        direction="SELL",
        units=units,
        asset=MERCEDES_BENZ_GETTEX,
        limit=AboveSpot(pct=Decimal("0.20")),
    )


def _market_buy(units: float = 1.0) -> MarketDescriptor:
    return MarketDescriptor(
        name="market_buy_equity",
        direction="BUY",
        units=units,
        asset=MERCEDES_BENZ_GETTEX,
    )


def teardown_function() -> None:
    unstub()


def _duplicate_order_error() -> ValidationError:
    """The vendor's rejection of a payload it has already seen.

    Shaped from a live sandbox response: the guard fires on ``place``
    (never on ``calculate``), carries no ``messageKey``, and names
    itself only in the problem detail's title.
    """
    return ValidationError(
        problem_detail=ProblemDetail(
            status=400,
            title="Duplicate order",
            detail=(
                "An order with the same details was already placed. "
                "Please wait a few seconds and try again."
            ),
        ),
    )


def test_a_duplicate_order_rejection_is_retried() -> None:
    """The guard clears in seconds, so the placement waits and resubmits."""
    attempts: list[int] = []

    def submit() -> str:
        attempts.append(1)
        if len(attempts) < 3:
            raise _duplicate_order_error()
        return "placed"

    assert submit_with_retry(submit, sleep=lambda _seconds: None) == "placed"
    assert len(attempts) == 3


def test_an_absorbed_duplicate_says_so(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """A silent absorb would hide the guard firing, and the match failing."""
    attempts: list[int] = []

    def submit() -> str:
        attempts.append(1)
        if len(attempts) < 2:
            raise _duplicate_order_error()
        return "placed"

    with caplog.at_level(logging.INFO, logger="sandbox.mutating"):
        submit_with_retry(submit, sleep=lambda _seconds: None)

    assert "duplicate" in caplog.text.lower()


def test_an_unrelated_rejection_is_not_retried() -> None:
    """Only the transient guards are absorbed; a real 400 surfaces."""
    rejection = ValidationError(
        problem_detail=ProblemDetail(status=400, title="Ungültiges Limit"),
    )

    def submit() -> str:
        raise rejection

    with pytest.raises(ValidationError) as caught:
        submit_with_retry(submit, sleep=lambda _seconds: None)

    assert caught.value is rejection


def test_a_guard_that_never_clears_surfaces_its_rejection() -> None:
    """The window is bounded, so a stuck guard fails the test it blocks."""
    attempts: list[int] = []

    def submit() -> str:
        attempts.append(1)
        raise _duplicate_order_error()

    with pytest.raises(ValidationError):
        submit_with_retry(submit, sleep=lambda _seconds: None)

    assert len(attempts) == PLACE_RETRY_MAX


def test_closing_sell_carries_the_size_the_opening_buy_was_stamped_with() -> None:
    """A filling BUY is flattened by a SELL of exactly the nudged size."""
    descriptor = stamp_descriptor(
        _market_buy(),
        run_id="run-one",
        site="tests/x.py::test_a",
    )
    placed = _PlacedPayloads()
    client = _stub_client(placed)

    close_filling_buy(
        cast(SmartbrokerClient, client),
        "P-MUT",
        CleanupRegistry(portfolio_id="P-MUT"),
        descriptor,
        lambda _cls: None,
        SimpleNamespace(number="N0"),
    )

    assert placed.units == [descriptor.units]


def test_bracket_legs_all_trade_the_resting_descriptors_size() -> None:
    """The BUY that opens and the SELL that flattens match the resting leg."""
    descriptor = stamp_descriptor(
        _limit_sell(units=3.0),
        run_id="run-one",
        site="tests/x.py::test_a",
    )
    placed = _PlacedPayloads()
    client = _stub_client(placed)
    _stub_resting_leg(client)

    failure = bracket_resting_sell(
        cast(SmartbrokerClient, client),
        "P-MUT",
        descriptor,
        CleanupRegistry(portfolio_id="P-MUT"),
        spot_resolver=lambda _isin, _exchange, _units: Decimal("100"),
        account_lookup=lambda _cls: None,
    )

    assert failure is None
    assert placed.units == [3.0, 3.0, 3.0]
