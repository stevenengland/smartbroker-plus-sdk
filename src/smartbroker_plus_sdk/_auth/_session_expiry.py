"""Session expiry: the fixed end of the refresh token, and its near-end warning.

The authorization server ends a session a fixed time after login, whatever
the refreshes in between. Every token response says how much of it is left
in ``refresh_expires_in``; this module turns that into an absolute instant
and warns once the end draws near, at most once per process per 24 hours for
each end date the warning prints. Pure bookkeeping, shared by the sync and
async OAuth clients and by the CLI.
"""

import logging
import os
import threading
import time
from datetime import datetime, timezone
from typing import Optional

logger = logging.getLogger(__name__)

NEAR_EXPIRY_THRESHOLD_SECS = 7 * 24 * 60 * 60

# How an ended session is recovered, in the library's words: the near-end
# warning and an ended session's message both say it. Both steps are needed:
# a login inside the still-open browser session inherits the old end date,
# so logging in again alone does not start a new session.
SESSION_RECOVERY = "log out, then log in to start a new session"
_WARNING_INTERVAL_SECS = 24 * 60 * 60

# The limit belongs to the process, not to a client: an application that
# builds a client per call would otherwise log the warning on every refresh.
# Keyed on the end date as the warning prints it, so sessions ending on one
# date share a notice. Times are on the monotonic clock, so stepping the
# wall clock neither repeats nor silences it. A forked child inherits it.
_warned_at: dict[str, float] = {}
_warned_lock = threading.Lock()


# A fork copies the lock as it stands, possibly held by a thread the child
# does not have. Forking only once the lock is free hands the child a lock it
# can take; the section it guards is a few dict operations, so a fork waits
# no longer than that.
if hasattr(os, "register_at_fork"):
    os.register_at_fork(
        before=_warned_lock.acquire,
        after_in_parent=_warned_lock.release,
        after_in_child=_warned_lock.release,
    )


def session_expiry_from(
    refresh_expires_in: Optional[float],
    now: float,
) -> Optional[float]:
    """Return the session expiry as Unix epoch seconds, or ``None`` if unknown.

    Args:
        refresh_expires_in: Seconds left in the session, as the token
            endpoint reports them. Absent or ``0`` means unknown.
        now: Wall-clock instant the response was received.

    Returns:
        ``now + refresh_expires_in``, or ``None`` when no positive value
        was supplied.
    """
    if refresh_expires_in is None or refresh_expires_in <= 0:
        return None
    return now + refresh_expires_in


def _warn_if_near(expires_at: Optional[float], now: float) -> None:
    if expires_at is None or expires_at - now > NEAR_EXPIRY_THRESHOLD_SECS:
        return
    end_date = datetime.fromtimestamp(expires_at, tz=timezone.utc).date().isoformat()
    with _warned_lock:
        elapsed = time.monotonic()
        lapsed = [
            date
            for date, warned_at in _warned_at.items()
            if elapsed - warned_at >= _WARNING_INTERVAL_SECS
        ]
        for date in lapsed:
            _warned_at.pop(date)
        if end_date in _warned_at:
            return
        _warned_at[end_date] = elapsed
    # Outside the lock: the application's handlers may block or call back.
    logger.warning("the session ends on %s (UTC); %s", end_date, SESSION_RECOVERY)


class SessionExpiryTracker:
    """Holds one client's session expiry and triggers its warning.

    The warning is a single ``WARNING`` record, emitted when the session
    is recorded to end within :data:`NEAR_EXPIRY_THRESHOLD_SECS`, at most
    once per process per 24 hours for each end date it prints, however many
    trackers record that end. It names the end date and the recovery path,
    never a token or an identifier.
    """

    def __init__(self) -> None:
        self._expires_at: Optional[float] = None

    @property
    def expires_at(self) -> Optional[float]:
        """Session expiry in Unix epoch seconds, or ``None`` if unknown."""
        return self._expires_at

    def record(self, refresh_expires_in: Optional[float]) -> None:
        """Replace the session expiry and warn if it is near.

        Args:
            refresh_expires_in: Seconds left in the session, or ``None``
                (or ``0``) when unknown.
        """
        now = time.time()
        self._expires_at = session_expiry_from(refresh_expires_in, now)
        _warn_if_near(self._expires_at, now)

    def restore(self, expires_at: Optional[float]) -> None:
        """Replace the session expiry with a known instant and warn if it is near.

        Reseeding hands back the instant the client handed out, in the same
        unit, so an end that has already passed stays an end rather than
        turning into unknown.

        Args:
            expires_at: Session expiry in Unix epoch seconds, or ``None``
                when unknown.
        """
        self._expires_at = expires_at
        _warn_if_near(expires_at, time.time())

    def clear(self) -> None:
        """Forget the session expiry; the warning's limit is the process's."""
        self._expires_at = None
