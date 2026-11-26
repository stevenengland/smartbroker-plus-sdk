"""How the CLI words the session expiry: the status line and the near-end notice."""

from datetime import datetime, timezone
from typing import Optional

from smartbroker_plus_sdk._auth._session_expiry import NEAR_EXPIRY_THRESHOLD_SECS

_DAY_SECS = 24 * 60 * 60
RECOVERY_STEPS = (
    "Run 'sbplus auth logout', then 'sbplus auth login' to start a new one."
)


def describe_session_end(expires_at: Optional[float], now: float) -> str:
    """Return the session end as a date and the days left, or ``unknown``.

    Args:
        expires_at: Session expiry in Unix epoch seconds, or ``None``.
        now: Wall-clock instant to count the days from.

    Returns:
        ``"<ISO date> (UTC), <n> days left"``, ``"… ended"`` once it has
        passed, or ``"unknown"`` when no end was recorded.
    """
    if expires_at is None:
        return "unknown"
    end_date = datetime.fromtimestamp(expires_at, tz=timezone.utc).date()
    return f"{end_date.isoformat()} (UTC), {_time_left(expires_at - now)}"


def near_end_notice(expires_at: Optional[float], now: float) -> Optional[str]:
    """Return the one-line notice for a session that ends within seven days.

    Args:
        expires_at: Session expiry in Unix epoch seconds, or ``None``.
        now: Wall-clock instant to compare against.

    Returns:
        The notice, or ``None`` when the end is unknown, already past or
        more than seven days away. A session already past is left to the
        rejected refresh to report.
    """
    if expires_at is None:
        return None
    remaining = expires_at - now
    if remaining <= 0 or remaining > NEAR_EXPIRY_THRESHOLD_SECS:
        return None
    return f"Your session ends on {describe_session_end(expires_at, now)}. {RECOVERY_STEPS}"


def _time_left(remaining: float) -> str:
    if remaining <= 0:
        return "ended"
    days = int(remaining // _DAY_SECS)
    if days == 0:
        return "less than a day left"
    if days == 1:
        return "1 day left"
    return f"{days} days left"
