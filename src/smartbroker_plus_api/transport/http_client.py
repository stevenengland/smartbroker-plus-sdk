"""Sync and async HTTP transport clients for the Smartbroker+ API."""

from types import MappingProxyType
from typing import Optional, TypeVar

import httpx
from pydantic import BaseModel, ValidationError as PydanticValidationError

from smartbroker_plus_api.exceptions import (
    AuthenticationError,
    AuthorizationError,
    NotFoundError,
    ServerError,
    SmartbrokerApiError,
    ValidationError,
    map_message_key_to_exception,
)
from smartbroker_plus_api.models.common import ProblemDetail

ModelT = TypeVar("ModelT", bound=BaseModel)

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


def _build_headers(
    bearer_token: str,
    api_key: str,
    extra_headers: Optional[dict[str, str]] = None,
) -> dict[str, str]:
    """Build the request headers with auth credentials."""
    headers: dict[str, str] = {
        "Authorization": f"Bearer {bearer_token}",
        "X-API-KEY": api_key,
    }
    if extra_headers:
        headers.update(extra_headers)
    return headers


def _exception_class_for_status(
    status_code: int,
) -> type[SmartbrokerApiError]:
    """Map an HTTP status code to the appropriate exception class."""
    mapped = _STATUS_CODE_EXCEPTION_MAP.get(status_code)
    if mapped:
        return mapped
    if _SERVER_ERROR_MIN <= status_code < _SERVER_ERROR_MAX:
        return ServerError
    return SmartbrokerApiError


def _parse_problem_detail(response: httpx.Response) -> Optional[ProblemDetail]:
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


def _raise_for_error_response(response: httpx.Response) -> None:
    """Translate an HTTP error response into an SDK exception."""
    problem = _parse_problem_detail(response)
    if problem and problem.message_key:
        exc_class = map_message_key_to_exception(problem.message_key)
        raise exc_class(problem_detail=problem)
    if problem:
        exc_class = _exception_class_for_status(response.status_code)
        raise exc_class(problem_detail=problem)
    exc_class = _exception_class_for_status(response.status_code)
    raise exc_class(f"HTTP {response.status_code}")


def _deserialize(response: httpx.Response, response_model: type[ModelT]) -> ModelT:
    """Deserialize a successful JSON response into a Pydantic model."""
    return response_model.model_validate(response.json())


class HttpClient:
    """Sync HTTP client for the Smartbroker+ API.

    Thin wrapper around ``httpx.Client`` that injects authentication
    headers, deserializes responses, and translates errors to SDK
    exceptions.
    """

    def __init__(
        self,
        client: httpx.Client,
        api_key: str,
        bearer_token: str,
    ) -> None:
        self._client = client
        self._api_key = api_key
        self.bearer_token = bearer_token

    def request(  # noqa: WPS211
        self,
        method: str,
        path: str,
        *,
        response_model: type[ModelT],
        json_body: Optional[object] = None,
        query_params: Optional[dict[str, str]] = None,
        headers: Optional[dict[str, str]] = None,
    ) -> ModelT:
        """Send an HTTP request and return the deserialized response.

        Args:
            method: HTTP method (GET, POST, etc.).
            path: URL path relative to the base URL.
            response_model: Pydantic model class to deserialize into.
            json_body: JSON-serializable request body.
            query_params: Query parameters.
            headers: Extra headers to merge with auth headers.

        Returns:
            Deserialized response as the specified Pydantic model.

        Raises:
            SmartbrokerApiError: On any HTTP error response.
        """
        merged_headers = _build_headers(
            self.bearer_token,
            self._api_key,
            headers,
        )
        response = self._client.request(
            method,
            path,
            headers=merged_headers,
            json=json_body,
            params=query_params,
        )
        if response.is_error:
            _raise_for_error_response(response)
        return _deserialize(response, response_model)


class AsyncHttpClient:
    """Async HTTP client for the Smartbroker+ API.

    Async counterpart to :class:`HttpClient`, wrapping
    ``httpx.AsyncClient``.
    """

    def __init__(
        self,
        client: httpx.AsyncClient,
        api_key: str,
        bearer_token: str,
    ) -> None:
        self._client = client
        self._api_key = api_key
        self.bearer_token = bearer_token

    async def request(  # noqa: WPS211
        self,
        method: str,
        path: str,
        *,
        response_model: type[ModelT],
        json_body: Optional[object] = None,
        query_params: Optional[dict[str, str]] = None,
        headers: Optional[dict[str, str]] = None,
    ) -> ModelT:
        """Send an async HTTP request and return the deserialized response.

        Args:
            method: HTTP method (GET, POST, etc.).
            path: URL path relative to the base URL.
            response_model: Pydantic model class to deserialize into.
            json_body: JSON-serializable request body.
            query_params: Query parameters.
            headers: Extra headers to merge with auth headers.

        Returns:
            Deserialized response as the specified Pydantic model.

        Raises:
            SmartbrokerApiError: On any HTTP error response.
        """
        merged_headers = _build_headers(
            self.bearer_token,
            self._api_key,
            headers,
        )
        response = await self._client.request(
            method,
            path,
            headers=merged_headers,
            json=json_body,
            params=query_params,
        )
        if response.is_error:
            _raise_for_error_response(response)
        return _deserialize(response, response_model)
