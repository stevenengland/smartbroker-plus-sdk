"""Shared HTTP response helpers for the transport layer."""

from collections.abc import Mapping
from typing import Optional, TypeVar, Union

import httpx
from pydantic import BaseModel

ModelT = TypeVar("ModelT", bound=BaseModel)

_QueryParamValue = Union[str, list[str]]
QueryParams = Optional[Mapping[str, _QueryParamValue]]


def deserialize(response: httpx.Response, response_model: type[ModelT]) -> ModelT:
    """Deserialize a successful JSON response into a Pydantic model."""
    return response_model.model_validate(response.json())


def deserialize_list(
    response: httpx.Response,
    response_model: type[ModelT],
) -> list[ModelT]:
    """Deserialize a JSON array response into a list of Pydantic models."""
    return [response_model.model_validate(entry) for entry in response.json()]
