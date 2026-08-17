"""Unit coverage for the order-model witness collector.

The readonly sweep that proves the by-id lookup needs no response model
of its own has to span every :class:`OrderModel`, or it establishes the
claim only for whichever models the sandbox most recently traded. The
mutating tier places MARKET orders in bulk, so the newest page drifts
towards a single model and the span has to be walked for rather than
assumed.
"""

from __future__ import annotations

from typing import Iterator, List

import pytest

from smartbroker_plus_sdk import OrderModel
from tests.sandbox._order_model_sweep import (  # private-import-allow: test-suite-internal helper
    collect_model_witnesses,
)


class _FakeOrder:
    """The two attributes the collector reads off a listed order."""

    def __init__(self, order_id: int, model: OrderModel) -> None:
        self.id = order_id
        self.model = model


def _orders(*models: OrderModel) -> List[_FakeOrder]:
    return [_FakeOrder(index, model) for index, model in enumerate(models)]


def _markets(count: int) -> List[_FakeOrder]:
    """A run of MARKET orders — the crowd the mutating tier leaves behind."""
    return _orders(*(OrderModel.MARKET for _ in range(count)))


def _counting(orders: List[_FakeOrder], counter: List[int]) -> Iterator[_FakeOrder]:
    """Yield orders, recording how many the collector actually pulled."""
    for order in orders:
        counter[0] += 1
        yield order


class TestSpansTheModels:
    def test_every_model_gets_a_witness(self) -> None:
        witnesses = collect_model_witnesses(_orders(*OrderModel), budget=100)

        assert set(witnesses) == set(OrderModel)

    def test_the_first_order_of_a_model_is_the_witness(self) -> None:
        first, second = _orders(OrderModel.MARKET, OrderModel.MARKET)

        witnesses = collect_model_witnesses([first, second], budget=100)

        assert witnesses[OrderModel.MARKET] is first

    def test_a_crowded_page_still_reaches_the_models_behind_it(self) -> None:
        """The case that broke the sweep: MARKET orders ahead of the rest."""
        crowd = _markets(60)
        behind = _orders(*OrderModel)

        witnesses = collect_model_witnesses(crowd + behind, budget=500)

        assert set(witnesses) == set(OrderModel)


class TestStopsEarly:
    def test_the_walk_ends_once_every_model_is_witnessed(self) -> None:
        """Laziness is the point: the caller pages while this consumes."""
        counter = [0]
        spanning = _orders(*OrderModel)
        trailing = _markets(50)

        collect_model_witnesses(_counting(spanning + trailing, counter), budget=500)

        assert counter[0] == len(OrderModel)


class TestBudget:
    def test_the_budget_caps_how_many_orders_are_examined(self) -> None:
        counter = [0]
        crowd = _markets(100)

        collect_model_witnesses(_counting(crowd, counter), budget=10)

        assert counter[0] == 10

    def test_an_exhausted_budget_returns_what_was_witnessed(self) -> None:
        crowd = _markets(100)

        witnesses = collect_model_witnesses(crowd, budget=10)

        assert set(witnesses) == {OrderModel.MARKET}

    def test_a_short_listing_ends_the_walk_before_the_budget(self) -> None:
        witnesses = collect_model_witnesses(_orders(OrderModel.LIMIT), budget=500)

        assert set(witnesses) == {OrderModel.LIMIT}

    def test_an_empty_listing_witnesses_nothing(self) -> None:
        assert collect_model_witnesses([], budget=500) == {}

    def test_a_non_positive_budget_is_rejected(self) -> None:
        with pytest.raises(ValueError, match="budget"):
            collect_model_witnesses(_orders(OrderModel.MARKET), budget=0)
