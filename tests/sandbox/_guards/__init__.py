"""Test-tier price-guard framework.

Public surface for descriptor authors: declarative price intents
(``BelowSpot``, ``AboveSpot``, ``SpotOffset``), the realtime
spot-discovery primitives (``resolve_spot`` and ``resolve_spot_async``),
the intent-to-price resolver (``resolve_intent``), the per-run price
offset (``nudged_price``), and the test-only error type
(``SpotResolutionError``).

Underscore-prefixed submodules are internal implementation detail —
import only from this package root.
"""

from ._errors import SpotResolutionError
from ._intents import AboveSpot, BelowSpot, PriceIntent, SpotOffset
from ._price_nudge import nudged_price
from ._resolver import resolve_intent
from ._spot import resolve_spot, resolve_spot_async

__all__ = [
    "AboveSpot",
    "BelowSpot",
    "PriceIntent",
    "SpotOffset",
    "SpotResolutionError",
    "nudged_price",
    "resolve_intent",
    "resolve_spot",
    "resolve_spot_async",
]
