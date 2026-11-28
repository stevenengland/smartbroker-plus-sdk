"""How a seeded token pair stands relative to now.

:class:`tests._seeding.Seeder` writes a cached pair whose expiry and session
end are stated relative to the moment it is written; these are the states a
test names.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

_DAY_SECS = 24 * 60 * 60
_HOUR_SECS = 60 * 60


@dataclass(frozen=True)
class TokenState:
    """How a seeded token pair stands relative to now.

    Attributes:
        expires_in: Seconds until the access token expires; negative is
            already expired.
        session_ends_in: Seconds until the login session ends, or ``None``
            when the cache records no end.
    """

    expires_in: float
    session_ends_in: Optional[float] = None


FRESH = TokenState(expires_in=_HOUR_SECS)
"""A bearer valid for an hour, no recorded session end."""

EXPIRED = TokenState(expires_in=-_HOUR_SECS)
"""A bearer that expired an hour ago: the next API call refreshes first."""


def session_ending_in(days: float, *, expires_in: float = _HOUR_SECS) -> TokenState:
    """A pair whose login session ends ``days`` from now.

    Within seven days the CLI prints its near-end notice to stderr and the
    SDK logs a WARNING the test must consume (see the
    ``session_end_warning`` fixture). A negative value is a session that has
    already ended.

    Args:
        days: Days until the session ends.
        expires_in: Seconds until the access token itself expires.

    Returns:
        The token state to pass as ``token=``.
    """
    return TokenState(expires_in=expires_in, session_ends_in=days * _DAY_SECS)
