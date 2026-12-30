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
    bare_message,
)
from smartbroker_plus_sdk._models._common import ProblemDetail
from smartbroker_plus_sdk._response_excerpt import excerpt, json_object, media_type

_SERVER_ERROR_MIN = 500
_SERVER_ERROR_MAX = 600
_PROBLEM_MEDIA_TYPE = "application/problem+json"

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
    body = json_object(response)
    if body is None or "status" not in body:
        return None
    try:
        return ProblemDetail.model_validate(body)
    except PydanticValidationError:
        return None


def _response_facts(
    response: httpx.Response, problem: Optional[ProblemDetail]
) -> tuple[Optional[str], Optional[str]]:
    """Content type and excerpt, both ``None`` for a genuine problem document."""
    content_type = media_type(response)
    if problem and content_type == _PROBLEM_MEDIA_TYPE:
        return None, None
    return content_type, excerpt(response)


def _exception_class_for(
    status_code: int, problem: Optional[ProblemDetail]
) -> type[SmartbrokerApiError]:
    message_key = problem.message_key if problem else None
    keyed_class = _MESSAGE_KEY_MAP.get(message_key) if message_key else None
    return keyed_class or exception_class_for_status(status_code)


def exception_for_response(response: httpx.Response) -> SmartbrokerApiError:
    """Translate an HTTP error response into an SDK exception.

    Attaches any parsed ProblemDetail to the exception. For known vendor
    messageKeys the most specific subclass is returned; for unknown keys
    the status code drives class selection, ensuring e.g. a 404 with an
    unknown messageKey becomes NotFoundError rather than ValidationError.
    A response that is no genuine problem document also leaves its content
    type and excerpt on the exception.

    Args:
        response: The error HTTP response.

    Returns:
        The appropriate SDK exception (not raised — caller must raise).
    """
    status_code = response.status_code
    problem = parse_problem_detail(response)
    content_type, body_excerpt = _response_facts(response, problem)
    exc_class = _exception_class_for(status_code, problem)
    return exc_class(
        "" if problem else bare_message(status_code, content_type),
        problem_detail=problem,
        status_code=status_code,
        response_content_type=content_type,
        response_excerpt=body_excerpt,
    )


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
    return exc_class(message or bare_message(status_code), status_code=status_code)
