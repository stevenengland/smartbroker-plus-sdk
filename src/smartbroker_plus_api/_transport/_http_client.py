"""Sync and async HTTP transport clients for the Smartbroker+ API."""

import inspect
import logging
from collections.abc import Awaitable
from typing import Callable, Optional, TypeVar, Union

import httpx
from pydantic import BaseModel

from smartbroker_plus_api._transport._response import (
    QueryParams,
    deserialize,
    deserialize_list,
    raise_for_error_response,
)

logger = logging.getLogger(__name__)

_LOG_REQUEST = "HTTP %s %s"
_LOG_RESPONSE = "HTTP %s %s -> %d"

ModelT = TypeVar("ModelT", bound=BaseModel)

BearerTokenSource = Union[str, Callable[[], str]]

_AsyncTokenResult = Union[str, Awaitable[str]]
AsyncBearerTokenSource = Union[str, Callable[[], _AsyncTokenResult]]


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


# Keep module-level aliases so existing callers are unaffected.
_raise_for_error_response = raise_for_error_response
_deserialize = deserialize
_deserialize_list = deserialize_list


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
        bearer_token: BearerTokenSource,
    ) -> None:
        self._client = client
        self._api_key = api_key
        self._bearer_token_source = bearer_token

    @property
    def bearer_token(self) -> str:
        """Resolve the current bearer token."""
        if callable(self._bearer_token_source):
            return self._bearer_token_source()
        return self._bearer_token_source

    @bearer_token.setter
    def bearer_token(self, source: BearerTokenSource) -> None:
        self._bearer_token_source = source

    def request(  # noqa: WPS211
        self,
        method: str,
        path: str,
        *,
        response_model: type[ModelT],
        json_body: Optional[object] = None,
        query_params: QueryParams = None,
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
        logger.debug(_LOG_REQUEST, method, path)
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
        logger.debug(_LOG_RESPONSE, method, path, response.status_code)
        if response.is_error:
            _raise_for_error_response(response)
        return _deserialize(response, response_model)

    def request_void(
        self,
        method: str,
        path: str,
        *,
        headers: Optional[dict[str, str]] = None,
    ) -> None:
        """Send an HTTP request that expects no response body.

        Args:
            method: HTTP method (DELETE, etc.).
            path: URL path relative to the base URL.
            headers: Extra headers to merge with auth headers.

        Raises:
            SmartbrokerApiError: On any HTTP error response.
        """
        logger.debug(_LOG_REQUEST, method, path)
        merged_headers = _build_headers(
            self.bearer_token,
            self._api_key,
            headers,
        )
        response = self._client.request(
            method,
            path,
            headers=merged_headers,
            json=None,
            params=None,
        )
        logger.debug(_LOG_RESPONSE, method, path, response.status_code)
        if response.is_error:
            _raise_for_error_response(response)

    def request_list(
        self,
        method: str,
        path: str,
        *,
        response_model: type[ModelT],
        query_params: QueryParams = None,
        headers: Optional[dict[str, str]] = None,
    ) -> list[ModelT]:
        """Send an HTTP request and return a deserialized list of models.

        Args:
            method: HTTP method (GET, POST, etc.).
            path: URL path relative to the base URL.
            response_model: Pydantic model class for each list item.
            query_params: Query parameters.
            headers: Extra headers to merge with auth headers.

        Returns:
            List of deserialized Pydantic models.

        Raises:
            SmartbrokerApiError: On any HTTP error response.
        """
        logger.debug(_LOG_REQUEST, method, path)
        merged_headers = _build_headers(
            self.bearer_token,
            self._api_key,
            headers,
        )
        response = self._client.request(
            method,
            path,
            headers=merged_headers,
            json=None,
            params=query_params,
        )
        logger.debug(_LOG_RESPONSE, method, path, response.status_code)
        if response.is_error:
            _raise_for_error_response(response)
        return _deserialize_list(response, response_model)


class AsyncHttpClient:
    """Async HTTP client for the Smartbroker+ API.

    Async counterpart to :class:`HttpClient`, wrapping
    ``httpx.AsyncClient``.
    """

    def __init__(
        self,
        client: httpx.AsyncClient,
        api_key: str,
        bearer_token: AsyncBearerTokenSource,
    ) -> None:
        self._client = client
        self._api_key = api_key
        self._bearer_token_source = bearer_token

    @property
    def bearer_token(self) -> str:
        """Resolve the current bearer token (sync-only fallback)."""
        if callable(self._bearer_token_source):
            token = self._bearer_token_source()
            if isinstance(token, str):
                return token
            return ""
        return self._bearer_token_source

    @bearer_token.setter
    def bearer_token(self, source: AsyncBearerTokenSource) -> None:
        self._bearer_token_source = source

    async def request(  # noqa: WPS211
        self,
        method: str,
        path: str,
        *,
        response_model: type[ModelT],
        json_body: Optional[object] = None,
        query_params: QueryParams = None,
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
        logger.debug(_LOG_REQUEST, method, path)
        bearer = await self._resolve_bearer_token()
        merged_headers = _build_headers(
            bearer,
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
        logger.debug(_LOG_RESPONSE, method, path, response.status_code)
        if response.is_error:
            _raise_for_error_response(response)
        return _deserialize(response, response_model)

    async def request_void(
        self,
        method: str,
        path: str,
        *,
        headers: Optional[dict[str, str]] = None,
    ) -> None:
        """Send an async HTTP request that expects no response body.

        Args:
            method: HTTP method (DELETE, etc.).
            path: URL path relative to the base URL.
            headers: Extra headers to merge with auth headers.

        Raises:
            SmartbrokerApiError: On any HTTP error response.
        """
        logger.debug(_LOG_REQUEST, method, path)
        bearer = await self._resolve_bearer_token()
        merged_headers = _build_headers(
            bearer,
            self._api_key,
            headers,
        )
        response = await self._client.request(
            method,
            path,
            headers=merged_headers,
            json=None,
            params=None,
        )
        logger.debug(_LOG_RESPONSE, method, path, response.status_code)
        if response.is_error:
            _raise_for_error_response(response)

    async def request_list(
        self,
        method: str,
        path: str,
        *,
        response_model: type[ModelT],
        query_params: QueryParams = None,
        headers: Optional[dict[str, str]] = None,
    ) -> list[ModelT]:
        """Send an async HTTP request and return a deserialized list of models.

        Args:
            method: HTTP method (GET, POST, etc.).
            path: URL path relative to the base URL.
            response_model: Pydantic model class for each list item.
            query_params: Query parameters.
            headers: Extra headers to merge with auth headers.

        Returns:
            List of deserialized Pydantic models.

        Raises:
            SmartbrokerApiError: On any HTTP error response.
        """
        logger.debug(_LOG_REQUEST, method, path)
        bearer = await self._resolve_bearer_token()
        merged_headers = _build_headers(
            bearer,
            self._api_key,
            headers,
        )
        response = await self._client.request(
            method,
            path,
            headers=merged_headers,
            json=None,
            params=query_params,
        )
        logger.debug(_LOG_RESPONSE, method, path, response.status_code)
        if response.is_error:
            _raise_for_error_response(response)
        return _deserialize_list(response, response_model)

    async def _resolve_bearer_token(self) -> str:
        """Resolve bearer token, awaiting if the source is a coroutine."""
        if callable(self._bearer_token_source):
            token = self._bearer_token_source()
            if inspect.isawaitable(token):
                return await token
            return token
        return self._bearer_token_source
