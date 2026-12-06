"""The authorization server a cached token pair is bound to."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class IssuerBinding:
    """The issuer binding a token row records with its pair.

    ``sbplus`` refreshes a row, and ends its session at logout, only at the
    authorization server the row records. The binding is stored as given:
    nothing checks that ``environment`` resolves to ``issuer``, and the CLI
    reads a row whose environment does not as one that records no
    authorization server.

    Attributes:
        issuer: The realm URL of the authorization server that issued the
            pair, as ``AuthEndpoints.auth_url`` gives it.
        environment: The named environment of the CLI login (``"sand"`` or
            ``"prod"``), or ``None`` for a custom authorization server. It
            claims the one credential the CLI allows per named environment,
            so it is given only for the row the CLI's own login writes; an
            application row leaves it out and reads as a login at the
            realm ``issuer`` names.
        alias: The alias the CLI shows and selects the login by, or ``None``.
    """

    issuer: str
    environment: Optional[str] = None
    alias: Optional[str] = None
