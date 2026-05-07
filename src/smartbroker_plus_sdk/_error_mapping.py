"""Centralized HTTP response → SDK exception mapping."""

from collections.abc import Awaitable
from types import MappingProxyType
from typing import Callable, Optional, TypeVar

import httpx
from pydantic import ValidationError as PydanticValidationError

from smartbroker_plus_sdk._exceptions import (
    AuthenticationError,
    AuthorizationError,
    NotFoundError,
    ServerError,
    SmartbrokerApiError,
    TwoFactorAuthFailedError,
    ValidationError,
    _MESSAGE_KEY_MAP,
)

_CascadeResult = TypeVar("_CascadeResult")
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

    Args:
        response: The HTTP response to parse.

    Returns:
        The parsed ProblemDetail, or None if the body is not a valid problem.
    """
    try:
        body = response.json()
    except ValueError:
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
    problem = parse_problem_detail(response)
    if problem and problem.message_key:
        exc_class = _MESSAGE_KEY_MAP.get(problem.message_key)
        if exc_class is not None:
            return exc_class(problem_detail=problem)
    if problem:
        return exception_class_for_status(response.status_code)(problem_detail=problem)
    return exception_class_for_status(response.status_code)(
        f"HTTP {response.status_code}"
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
    return exc_class(message or f"HTTP {status_code}")


def _raise_two_factor_auth_failed(after_refresh: bool) -> None:
    suffix = (
        "persistent 401 after bearer refresh"
        if after_refresh
        else "bearer outside safety margin"
    )
    raise TwoFactorAuthFailedError("2FA-guarded request rejected: {0}".format(suffix))


def cascade_two_factor_request(
    attempt: Callable[[], _CascadeResult],
    bearer_is_stale: Callable[[], bool],
    bearer_refresher: Callable[[], object],
) -> _CascadeResult:
    """Apply the local-state-first 401 decision for 2FA-guarded endpoints.

    Calls ``attempt()``.  On ``AuthenticationError`` (HTTP 401): if the cached
    bearer is outside its 60-second safety margin the error is attributed to
    the 2FA token and ``TwoFactorAuthFailedError`` is raised immediately.
    Otherwise the bearer is refreshed and ``attempt()`` is retried exactly
    once; a persistent 401 still raises ``TwoFactorAuthFailedError``.

    Args:
        attempt: Callable that performs (and re-performs) the guarded request.
        bearer_is_stale: Returns ``True`` when the bearer is outside its
            60-second safety margin.
        bearer_refresher: Forces an OAuth bearer refresh.

    Returns:
        The return value of ``attempt()`` on success.

    Raises:
        TwoFactorAuthFailedError: On any 401 that cannot be resolved.
    """
    first_auth_error = None
    try:
        return attempt()
    except AuthenticationError as exc:
        first_auth_error = exc
    if bearer_is_stale():
        _raise_two_factor_auth_failed(after_refresh=False)
    bearer_refresher()
    try:
        return attempt()
    except AuthenticationError:
        _raise_two_factor_auth_failed(after_refresh=True)
    raise first_auth_error  # unreachable; satisfies type checker


async def async_cascade_two_factor_request(
    attempt: Callable[[], Awaitable[_CascadeResult]],
    bearer_is_stale: Callable[[], bool],
    bearer_refresher: Callable[[], Awaitable[object]],
) -> _CascadeResult:
    """Async variant of :func:`cascade_two_factor_request`.

    Args:
        attempt: Async callable that performs (and re-performs) the guarded
            request.
        bearer_is_stale: Sync callable returning ``True`` when the bearer is
            outside its 60-second safety margin.
        bearer_refresher: Async callable that forces an OAuth bearer refresh.

    Returns:
        The return value of ``attempt()`` on success.

    Raises:
        TwoFactorAuthFailedError: On any 401 that cannot be resolved.
    """
    first_auth_error = None
    try:
        return await attempt()
    except AuthenticationError as exc:
        first_auth_error = exc
    if bearer_is_stale():
        _raise_two_factor_auth_failed(after_refresh=False)
    await bearer_refresher()
    try:
        return await attempt()
    except AuthenticationError:
        _raise_two_factor_auth_failed(after_refresh=True)
    raise first_auth_error  # unreachable; satisfies type checker
