"""SDK exception hierarchy for Smartbroker+ API errors."""

from types import MappingProxyType
from typing import Optional

from smartbroker_plus_api._models._common import ProblemDetail


class SmartbrokerApiError(Exception):
    """Base exception for all Smartbroker+ API errors."""

    def __init__(
        self,
        message: str = "",
        problem_detail: Optional[ProblemDetail] = None,
    ) -> None:
        self.problem_detail = problem_detail
        if not message and problem_detail:
            parts = []
            if problem_detail.title:
                parts.append(problem_detail.title)
            if problem_detail.detail:
                parts.append(problem_detail.detail)
            message = ": ".join(parts) if parts else f"HTTP {problem_detail.status}"
        super().__init__(message)


class AuthenticationError(SmartbrokerApiError):
    """Raised on HTTP 401 — invalid or expired credentials."""


class AuthorizationError(SmartbrokerApiError):
    """Raised on HTTP 403 — insufficient permissions."""


class NotFoundError(SmartbrokerApiError):
    """Raised on HTTP 404 — requested resource does not exist."""


class ValidationError(SmartbrokerApiError):
    """Raised on HTTP 400/412 — request validation failed."""


class OrderRejectedError(ValidationError):
    """Raised when the vendor rejects an order (messageKey: ORDER_REJECTED)."""


class InsufficientBalanceError(ValidationError):
    """Raised when the sell balance is insufficient (messageKey: INSUFFICIENT_BALANCE)."""


class BuyingPowerExceededError(ValidationError):
    """Raised when buying power is exceeded (messageKey: BUYINGPOWER_EXCEEDED)."""


class ServerError(SmartbrokerApiError):
    """Raised on HTTP 5xx — vendor server-side failure."""


class TwoFactorError(SmartbrokerApiError):
    """Raised when the 2FA token flow fails (timeout, rejection, etc.)."""


class RetryExhaustedError(SmartbrokerApiError):
    """Raised when all retry attempts have been exhausted."""


_MESSAGE_KEY_MAP = MappingProxyType(
    {
        "ORDER_REJECTED": OrderRejectedError,
        "INSUFFICIENT_BALANCE": InsufficientBalanceError,
        "BUYINGPOWER_EXCEEDED": BuyingPowerExceededError,
        "FALSELIMITSTEP": ValidationError,
        "FALSELIMITSTEP_TRAILSTOP": ValidationError,
        "STOPLIMIT_LOW": ValidationError,
        "MININVAMT_NOTREACHED": ValidationError,
        "PENNYSTOCKS_MANDATORYLIMIT": ValidationError,
        "NUMBERS_NOT_ALLOWED": ValidationError,
        "ASSET_NOT_FOUND": NotFoundError,
    }
)


def map_message_key_to_exception(message_key: str) -> type[SmartbrokerApiError]:
    """Map a vendor messageKey to the appropriate exception class.

    Args:
        message_key: The messageKey value from a ProblemDetail response.

    Returns:
        The exception class to raise. Defaults to ValidationError for unknown keys.
    """
    return _MESSAGE_KEY_MAP.get(message_key, ValidationError)
