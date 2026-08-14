"""Per-run discriminator for mutating-tier order payloads.

The vendor rejects an order whose details repeat one it has already
seen, so two runs of the tier must not submit byte-identical payloads.
A descriptor carrying a resting price is stamped with a per-run tick
offset derived from the session run id, which moves the price without
changing what the order costs.

Models with no resting price — MARKET and QUOTE — are left alone. Order
size is the only field they could vary, and the vendor rejects a
fractional equity size outright while whole units cost real money, so
their duplicates are absorbed at submission instead; see
:func:`tests.sandbox.mutating._round_trip.submit_with_retry`.

The derivation is a hash, never an integer parse: ``SB_SANDBOX_RUN_ID``
is echoed unchecked from the environment and is not guaranteed to be
hexadecimal, or short, or ASCII. It is also :mod:`hashlib` rather than
:func:`hash`, whose per-process salt would make a pinned run id
reproduce only within a single interpreter.
"""

from __future__ import annotations

import hashlib
from dataclasses import fields, replace
from typing import Any, Callable, TypeVar, cast

from ._descriptors import OrderDescriptor

PRICE_NUDGE_TICK_SPACE = 256
"""Whole ticks a resting price may be moved away from spot.

Bounded well inside the descriptors' own spot offsets (20 % of a ~50 EUR
instrument, so ~10 EUR against a 2.56 EUR ceiling at the 0.01 equity
tick) — the nudged price stays far from spot and never fills.
"""

_PRICE_NUDGE_FIELD = "price_nudge_ticks"

RunNudger = Callable[[Any], Any]
"""Stamps a descriptor with the running node's discriminator.

Supplied by the ``run_nudge`` fixture; the descriptor type is echoed
back unchanged, which the fixture cannot express to the type checker
across the whole descriptor family.
"""


D = TypeVar("D", bound=OrderDescriptor)


def derive_price_nudge(run_id: str, *, descriptor_name: str, site: str) -> int:
    """Derive a bounded tick offset for one placement.

    Pure in its three inputs, so a rerun of the same node under a
    pinned ``SB_SANDBOX_RUN_ID`` rebuilds the same payload, while two
    nodes placing the same descriptor in one run do not.

    Args:
        run_id: The session run id, honoured verbatim and hashed.
        descriptor_name: The descriptor's stable identifier.
        site: The placement site — the pytest node id under the tier,
            the corpus slot under the capture operator.

    Returns:
        Whole ticks, inside :data:`PRICE_NUDGE_TICK_SPACE`.
    """
    seed = "\x00".join((run_id, descriptor_name, site)).encode("utf-8")
    digest = hashlib.blake2s(seed, digest_size=8).digest()
    return int.from_bytes(digest, "big") % PRICE_NUDGE_TICK_SPACE


def stamp_descriptor(descriptor: D, *, run_id: str, site: str) -> D:
    """Return ``descriptor`` carrying the discriminator for one placement.

    The composed entry point both consumers use: the tier's
    ``run_nudge`` fixture, which passes the running node's id as the
    site, and the capture operator, which passes the corpus slot.

    Args:
        descriptor: The descriptor to stamp. Left unmodified.
        run_id: The session run id, honoured verbatim.
        site: The placement site.

    Returns:
        A stamped copy of ``descriptor``, or ``descriptor`` itself when
        its model carries no resting price to move.
    """
    return apply_price_nudge(
        descriptor,
        derive_price_nudge(run_id, descriptor_name=descriptor.name, site=site),
    )


def apply_price_nudge(descriptor: D, ticks: int) -> D:
    """Return a copy of ``descriptor`` resting ``ticks`` further from spot.

    Args:
        descriptor: The descriptor to stamp. Left unmodified.
        ticks: The tick offset to apply.

    Returns:
        A new descriptor of the same type with its tick offset set, or
        ``descriptor`` unchanged when its model carries no price field.
    """
    concrete = cast(Any, descriptor)
    if _PRICE_NUDGE_FIELD not in {field.name for field in fields(concrete)}:
        return descriptor
    return cast(D, replace(concrete, **{_PRICE_NUDGE_FIELD: ticks}))
