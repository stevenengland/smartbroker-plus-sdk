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


APPLE_EQUITY = _AssetRef(
    isin="US67066G1040",
    exchange="NAD",
    asset_class="EQUITY",
)

APPLE_EQUITY_GETTEX = _AssetRef(
    isin="US67066G1040",
    exchange="GETTEX",
    asset_class="EQUITY",
)

MERCEDES_BENZ_EDG = _AssetRef(
    isin="DE0007100000",
    exchange="EDG",
    asset_class="EQUITY",
    custody_country="DE",
)


BITCOIN_CRYPTO = _AssetRef(
    isin="XC000A2YY6Q6",
    exchange="HYPHE",
    asset_class="CRYPTO",
    custody_country="DE_CRYPTO",
)
