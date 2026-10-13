"""Centralized HTTP response → SDK exception mapping."""

from types import MappingProxyType
from typing import Optional

import httpx
from pydantic import ValidationError as PydanticValidationError

from smartbroker_plus_sdk._exceptions import (
    AuthenticationError,
    AuthorizationError,
    BuyingPowerExceededError,
    InsufficientBalanceError,
    InvalidLimitStepError,
)
from smartbroker_plus_sdk._exceptions import (
    MinimumInvestmentExceedsBuyingPowerError,
    MinimumInvestmentNotReachedError,
    NotFoundError,
    NumbersNotAllowedError,
    OrderRejectedError,
)
from smartbroker_plus_sdk._exceptions import (
    PennyStockLimitRequiredError,
    PriceQueryFailedError,
    ServerError,
    SmartbrokerApiError,
)
from smartbroker_plus_sdk._exceptions import (
    StopLimitTooLowError,
    TurboCertificateNotAllowedError,
    ValidationError,
)
from smartbroker_plus_sdk._models._common import ProblemDetail

_SERVER_ERROR_MIN = 500
_SERVER_ERROR_MAX = 600

_STATUS_CODE_EXCEPTION_MAP = MappingProxyType(
    {
        400: ValidationError,
        401: AuthenticationError,
        403: AuthorizationError,
        404: NotFoundError,
        412: ValidationError,
    }
)

# Partial by design: a key earns a dedicated class only when there is a
# reason for one, and callers read the key for everything else. See
# docs/decisions/exposed-message-key-over-exhaustive-refusal-classes.md.
_MESSAGE_KEY_MAP = MappingProxyType(
    {
        "ORDER_REJECTED": OrderRejectedError,
        "INSUFFICIENT_BALANCE": InsufficientBalanceError,
        "BUYINGPOWER_EXCEEDED": BuyingPowerExceededError,
        "FALSELIMITSTEP": InvalidLimitStepError,
        "FALSELIMITSTEP_TRAILSTOP": InvalidLimitStepError,
        "STOPLIMIT_LOW": StopLimitTooLowError,
        "MININVAMT_NOTREACHED": MinimumInvestmentNotReachedError,
        "PENNYSTOCKS_MANDATORYLIMIT": PennyStockLimitRequiredError,
        "NUMBERS_NOT_ALLOWED": NumbersNotAllowedError,
        "TURBOCERTIFICATE_NOT_ALLOWED": TurboCertificateNotAllowedError,
        "MININVAMOUNT_EXCEEDS_BP": MinimumInvestmentExceedsBuyingPowerError,
        "ASSET_NOT_FOUND": NotFoundError,
        "REQUEST_ERROR": PriceQueryFailedError,
    }
)


def exception_class_for_status(status_code: int) -> type[SmartbrokerApiError]:
    """Map an HTTP status code to the appropriate exception class.

    Args:
        status_code: The HTTP status code.

    Returns:
        The most specific exception class for the status code.
    """
    mapped = _STATUS_CODE_EXCEPTION_MAP.get(status_code)
    if mapped:
        return mapped
    if _SERVER_ERROR_MIN <= status_code < _SERVER_ERROR_MAX:
        return ServerError
    return SmartbrokerApiError


def parse_problem_detail(response: httpx.Response) -> Optional[ProblemDetail]:
    """Attempt to parse a ProblemDetail from the response body.

    A body that was never read counts as absent, not as an error: when a
    response hook raises, the client closes the response on its way out,
    and the body is unrecoverable by the time the failure is translated.

    Args:
        response: The HTTP response to parse.

    Returns:
        The parsed ProblemDetail, or None if the body is not a valid problem.
    """
    try:
        body = response.json()
    except (ValueError, httpx.StreamError):
        return None
    if not isinstance(body, dict) or "status" not in body:
        return None
    try:
        return ProblemDetail.model_validate(body)
    except PydanticValidationError:
        return None


def exception_for_response(response: httpx.Response) -> SmartbrokerApiError:
    """Translate an HTTP error response into an SDK exception.

    Attaches any parsed ProblemDetail to the exception. For known vendor
    messageKeys the most specific subclass is returned; for unknown keys
    the status code drives class selection, ensuring e.g. a 404 with an
    unknown messageKey becomes NotFoundError rather than ValidationError.

    Args:
        response: The error HTTP response.

    Returns:
        The appropriate SDK exception (not raised — caller must raise).
    """
    status_code = response.status_code
    problem = parse_problem_detail(response)
    if problem and problem.message_key:
        exc_class = _MESSAGE_KEY_MAP.get(problem.message_key)
        if exc_class is not None:
            return exc_class(problem_detail=problem, status_code=status_code)
    status_class = exception_class_for_status(status_code)
    if problem:
        return status_class(problem_detail=problem, status_code=status_code)
    return status_class(f"HTTP {status_code}", status_code=status_code)


def exception_for_status(
    status_code: int,
    message: Optional[str] = None,
) -> SmartbrokerApiError:
    """Build an SDK exception from an HTTP status code.

    Args:
        status_code: The HTTP status code.
        message: Optional human-readable message. Defaults to ``HTTP <code>``.

    Returns:
        The appropriate SDK exception (not raised — caller must raise).
    """
    exc_class = exception_class_for_status(status_code)
    return exc_class(message or f"HTTP {status_code}", status_code=status_code)
