"""Curated ISIN assets for mutating-tier sandbox tests.

Import-light by design: no SDK imports. Each constant is a frozen
``_AssetRef`` keyed by asset class (``EQUITY`` / ``CRYPTO``) so order
descriptors can branch on crypto-specific wire fields at build time.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class _AssetRef:
    """Reference to a single curated sandbox asset.

    Args:
        isin: Instrument ISIN.
        exchange: Exchange short code (``coperitusNaming``).
        asset_class: ``"EQUITY"`` or ``"CRYPTO"``.
        custody_country: Custody country code; required for crypto.
    """

    isin: str
    exchange: str
    asset_class: str
    custody_country: Optional[str] = None


MERCEDES_BENZ_GETTEX = _AssetRef(
    isin="DE0007100000",
    exchange="GETTEX",
    asset_class="EQUITY",
    custody_country="DE",
)


DEUTSCHE_TELEKOM_GETTEX = _AssetRef(
    isin="DE0005557508",
    exchange="GETTEX",
    asset_class="EQUITY",
    custody_country="DE",
)
"""A second equity on the same venue as :data:`MERCEDES_BENZ_GETTEX`.

Exists for the scenarios that need the depot to hold more than one
instrument at once, which one curated asset cannot express.

Chosen on observed evidence rather than on a capability flag: the
captured account-transactions corpus records a settled BUY booking for
this ISIN on this account, in the same state as the Mercedes bookings
beside it. Sharing GETTEX with the reference equity is the other half of
the choice — a second venue would keep its own hours, and the venue
probe reads one exchange.
"""


BITCOIN_CRYPTO = _AssetRef(
    isin="XC000A2YY6Q6",
    exchange="HYPHE",
    asset_class="CRYPTO",
    custody_country="DE_CRYPTO",
)
