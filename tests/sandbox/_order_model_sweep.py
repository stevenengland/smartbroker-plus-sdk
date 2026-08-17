"""Collect one witness order per :class:`OrderModel` from a listing.

The readonly by-id sweep rests on a claim about *every* order model —
that none of them carries a wire field the shared ``Order`` model does
not declare. A sweep of the newest N orders can only make that claim for
the models those N happen to contain, and the mutating tier places
MARKET orders in bulk, so the newest page drifts towards one model with
every run. On 2026-08-15 the sweep first failed missing ``LIMIT`` and
then, after further runs, missing ``QUOTE``.

Walking for the span rather than taking the newest page fixes that at
both ends: it reaches the models the crowd pushed off the front, and it
costs *fewer* lookups than before, because one witness per model is all
the claim needs — seven lookups instead of fifty near-identical ones.

The walk is lazy and bounded. It consumes the listing only until every
model has a witness, so a portfolio whose first page already spans the
models never pages a second time; and it stops after ``budget`` orders
either way, so a portfolio that genuinely lacks a model cannot walk its
whole history looking for one.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable

from smartbroker_plus_sdk import OrderModel


def collect_model_witnesses(
    orders: Iterable[Any],
    *,
    budget: int,
) -> Dict[OrderModel, Any]:
    """Return the first order seen for each order model.

    Args:
        orders: Listed orders, newest first. Consumed lazily — pass a
            generator (``orders.iter_all``) and the unexamined tail is
            never fetched.
        budget: Maximum number of orders to examine. Caps the walk on a
            portfolio that does not contain every model at all.

    Returns:
        Each :class:`OrderModel` found, mapped to the first order
        carrying it. Missing keys are the models the walk did not reach
        within ``budget`` — the caller decides what that means.

    Raises:
        ValueError: If ``budget`` is not positive.
    """
    if budget < 1:
        raise ValueError(f"budget must be >= 1, got {budget}")

    witnesses: Dict[OrderModel, Any] = {}
    for examined, order in enumerate(orders, start=1):
        witnesses.setdefault(order.model, order)
        if len(witnesses) == len(OrderModel) or examined >= budget:
            break
    return witnesses
