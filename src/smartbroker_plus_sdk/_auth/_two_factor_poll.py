"""Sync-pure 2FA token-flow decisions.

All functions are pure: no I/O, no httpx, no side effects.
"""

import time as time
from dataclasses import dataclass
from typing import Callable, Generator, Optional, Union

from smartbroker_plus_sdk._exceptions import (
    TwoFactorApprovalTimeoutError,
    TwoFactorCause,
    TwoFactorError,
    TwoFactorTokenExpiredError,
)
from smartbroker_plus_sdk._models._auth import (
    ApprovalRequiredError,
    Token,
    TokenStatus,
)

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
        raise TwoFactorError(
            "poll_interval must be positive", cause=TwoFactorCause.INVALID_ARGUMENT
        )
    if timeout <= 0:
        raise TwoFactorError(
            "timeout must be positive", cause=TwoFactorCause.INVALID_ARGUMENT
        )


def classify_create_result(create_result: "ApprovalRequiredError | Token") -> Token:
    """Pure decision: interpret the create-token result.

    Args:
        create_result: Value returned by ``create_token`` — either a ready
            ``Token`` or an ``ApprovalRequiredError`` for a device-bound
            token that still needs out-of-band approval.

    Returns:
        The ready ``Token`` when no approval is required.

    Raises:
        TwoFactorError: When the result signals that device-bound approval
            is required.
    """
    if isinstance(create_result, ApprovalRequiredError):
        raise TwoFactorError(
            "Device-bound token requires approval",
            cause=TwoFactorCause.DEVICE_APPROVAL_REQUIRED,
        )
    return create_result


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
        raise TwoFactorError(
            "Token service returned no token ID", cause=TwoFactorCause.NO_TOKEN_ID
        )
    return _run(token.id, token.exp, poll_interval, timeout, now)


def _approved_or_raise(status: TokenStatus, token_id: str) -> Optional[Return]:
    """Return Return on APPROVED, raise on terminal status, None on PENDING."""
    if status == TokenStatus.APPROVED:
        return Return(token_id)
    if status in _TERMINAL_STATUSES:
        raise TwoFactorError("2FA token rejected", cause=TwoFactorCause.TOKEN_REJECTED)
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
