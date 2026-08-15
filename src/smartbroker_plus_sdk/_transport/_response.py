"""Shared HTTP response helpers for the transport layer."""

from collections.abc import Mapping
from typing import Optional, TypeVar, Union

import httpx
from pydantic import BaseModel
from pydantic import ValidationError as PydanticValidationError

from smartbroker_plus_sdk._exceptions import ResponseParseError

ModelT = TypeVar("ModelT", bound=BaseModel)

_QueryParamValue = Union[str, list[str]]
QueryParams = Optional[Mapping[str, _QueryParamValue]]

_NOT_JSON = "response body is not valid JSON"
_NOT_A_LIST = "response body is not a JSON array"
_WRONG_SHAPE = "response body does not match {model}"


def _parse_error(response: httpx.Response, reason: str) -> ResponseParseError:
    """Build the hierarchy member for an unusable success body.

    Args:
        response: The response whose body could not be used.
        reason: What was wrong with the body.

    Returns:
        A :class:`ResponseParseError` carrying the HTTP status.
    """
    return ResponseParseError(reason, status_code=response.status_code)


def _json_body(response: httpx.Response) -> object:
    """Decode the response body as JSON, translating a decode failure.

    Args:
        response: The response to decode.

    Returns:
        The decoded JSON value.

    Raises:
        ResponseParseError: When the body is not valid JSON.
    """
    try:
        return response.json()
    except ValueError as exc:
        raise _parse_error(response, _NOT_JSON) from exc


def deserialize(response: httpx.Response, response_model: type[ModelT]) -> ModelT:
    """Deserialize a successful JSON response into a Pydantic model.

    Args:
        response: The response to deserialize.
        response_model: Pydantic model class to validate against.

    Returns:
        The validated model.

    Raises:
        ResponseParseError: When the body is not valid JSON or does not
            satisfy *response_model*. The originating parser exception
            is preserved as ``__cause__``.
    """
    payload = _json_body(response)
    try:
        return response_model.model_validate(payload)
    except PydanticValidationError as exc:
        raise _parse_error(
            response, _WRONG_SHAPE.format(model=response_model.__name__)
        ) from exc


def deserialize_list(
    response: httpx.Response,
    response_model: type[ModelT],
) -> list[ModelT]:
    """Deserialize a JSON array response into a list of Pydantic models.

    Args:
        response: The response to deserialize.
        response_model: Pydantic model class for each list item.

    Returns:
        The validated models, in wire order.

    Raises:
        ResponseParseError: When the body is not valid JSON, is not a
            JSON array, or holds an entry that does not satisfy
            *response_model*. A parser exception, where one exists, is
            preserved as ``__cause__``. A body that is not an array has
            none: a JSON object would otherwise iterate as its keys and
            deserialize to an empty list.
    """
    payload = _json_body(response)
    if not isinstance(payload, list):
        raise _parse_error(response, _NOT_A_LIST)
    try:
        return [response_model.model_validate(entry) for entry in payload]
    except PydanticValidationError as exc:
        raise _parse_error(
            response, _WRONG_SHAPE.format(model=response_model.__name__)
        ) from exc
