"""Sync-pure 2FA poll state machine.

All functions are pure: no I/O, no httpx, no side effects.
"""

import time as time
from dataclasses import dataclass
from typing import Callable, Generator, Optional, Union

from smartbroker_plus_sdk._exceptions import (
    TwoFactorApprovalTimeoutError,
    TwoFactorError,
    TwoFactorTokenExpiredError,
)
from smartbroker_plus_sdk._models._auth import Token, TokenStatus

_TERMINAL_STATUSES = frozenset((TokenStatus.INVALIDATED, TokenStatus.GRACE_PERIOD))


@dataclass(frozen=True)
class Poll:
    """Instruct the driver to poll token status."""

    token_id: str


@dataclass(frozen=True)
class Sleep:
    """Instruct the driver to wait before the next poll."""

    delay: float


@dataclass(frozen=True)
class Return:
    """Terminal success: token is approved."""

    token_id: str


PollAction = Union[Poll, Sleep, Return]


def validate_poll_args(poll_interval: float, timeout: float) -> None:
    """Raise TwoFactorError if args are non-positive."""
    if poll_interval <= 0:
        raise TwoFactorError("poll_interval must be positive")
    if timeout <= 0:
        raise TwoFactorError("timeout must be positive")


def poll_flow(
    token: Token,
    poll_interval: float,
    timeout: float,
    *,
    now: Callable[[], float] = time.time,
) -> Generator[PollAction, Optional[TokenStatus], None]:
    """Validate eagerly and return the poll generator.

    Args:
        token: The newly created 2FA token to poll.
        poll_interval: Seconds between polls.
        timeout: Maximum seconds before giving up.
        now: Wall-clock source for the token-expiry check; defaults to
            ``time.time``. Injectable for daemons and deterministic tests.
            The approval deadline stays on a real monotonic clock.

    Returns:
        A generator that yields Poll/Sleep/Return actions.

    Raises:
        TwoFactorError: On invalid args or missing token ID (before first yield).
    """
    validate_poll_args(poll_interval, timeout)
    if not token.id:
        raise TwoFactorError("Token service returned no token ID")
    return _run(token.id, token.exp, poll_interval, timeout, now)


def _approved_or_raise(status: TokenStatus, token_id: str) -> Optional[Return]:
    """Return Return on APPROVED, raise on terminal status, None on PENDING."""
    if status == TokenStatus.APPROVED:
        return Return(token_id)
    if status in _TERMINAL_STATUSES:
        raise TwoFactorError("2FA token rejected")
    return None


def _run(
    token_id: str,
    token_exp: int,
    poll_interval: float,
    timeout: float,
    now: Callable[[], float],
) -> Generator[PollAction, Optional[TokenStatus], None]:
    deadline = time.monotonic() + timeout
    while True:
        if now() >= token_exp:
            raise TwoFactorTokenExpiredError("2FA token expired before approval")
        if time.monotonic() >= deadline:
            raise TwoFactorApprovalTimeoutError("2FA approval timed out")
        polled_status = yield Poll(token_id)
        assert polled_status is not None
        terminal = _approved_or_raise(polled_status, token_id)
        if terminal is not None:
            yield terminal
            return
        yield Sleep(poll_interval)
