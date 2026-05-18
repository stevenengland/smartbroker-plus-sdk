"""Test-tier price-guard framework.

Public surface for descriptor authors: declarative price intents
(``BelowSpot``, ``AboveSpot``, ``SpotOffset``), the realtime
spot-discovery primitives (``resolve_spot`` and ``resolve_spot_async``),
the intent-to-price resolver (``resolve_intent``), and the test-only
error type (``SpotResolutionError``).

Underscore-prefixed submodules are internal implementation detail —
import only from this package root.
"""

from tests.sandbox._guards._errors import SpotResolutionError
from tests.sandbox._guards._intents import (
    AboveSpot,
    BelowSpot,
    PriceIntent,
    SpotOffset,
)
from tests.sandbox._guards._resolver import resolve_intent
from tests.sandbox._guards._spot import resolve_spot, resolve_spot_async

__all__ = [
    "AboveSpot",
    "BelowSpot",
    "PriceIntent",
    "SpotOffset",
    "SpotResolutionError",
    "resolve_intent",
    "resolve_spot",
    "resolve_spot_async",
]
