"""Shared HTTP response helpers for the transport layer."""

from collections.abc import Mapping
from types import MappingProxyType
from typing import Optional, TypeVar, Union

import httpx
from pydantic import BaseModel, ValidationError as PydanticValidationError

from smartbroker_plus_api._exceptions import (
    AuthenticationError,
    AuthorizationError,
    NotFoundError,
    ServerError,
    SmartbrokerApiError,
    ValidationError,
    map_message_key_to_exception,
)
from smartbroker_plus_api._models._common import ProblemDetail

ModelT = TypeVar("ModelT", bound=BaseModel)

_QueryParamValue = Union[str, list[str]]
QueryParams = Optional[Mapping[str, _QueryParamValue]]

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


def exception_class_for_status(
    status_code: int,
) -> type[SmartbrokerApiError]:
    """Map an HTTP status code to the appropriate exception class."""
    mapped = _STATUS_CODE_EXCEPTION_MAP.get(status_code)
    if mapped:
        return mapped
    if _SERVER_ERROR_MIN <= status_code < _SERVER_ERROR_MAX:
        return ServerError
    return SmartbrokerApiError


def parse_problem_detail(response: httpx.Response) -> Optional[ProblemDetail]:
    """Attempt to parse a ProblemDetail from the response body."""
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


def raise_for_error_response(response: httpx.Response) -> None:
    """Translate an HTTP error response into an SDK exception."""
    problem = parse_problem_detail(response)
    if problem and problem.message_key:
        exc_class = map_message_key_to_exception(problem.message_key)
        raise exc_class(problem_detail=problem)
    if problem:
        exc_class = exception_class_for_status(response.status_code)
        raise exc_class(problem_detail=problem)
    exc_class = exception_class_for_status(response.status_code)
    raise exc_class(f"HTTP {response.status_code}")


def deserialize(response: httpx.Response, response_model: type[ModelT]) -> ModelT:
    """Deserialize a successful JSON response into a Pydantic model."""
    return response_model.model_validate(response.json())


def deserialize_list(
    response: httpx.Response,
    response_model: type[ModelT],
) -> list[ModelT]:
    """Deserialize a JSON array response into a list of Pydantic models."""
    return [response_model.model_validate(entry) for entry in response.json()]
