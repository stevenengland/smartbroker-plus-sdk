"""Sync and async HTTP transport clients using Keycloak bearer-only auth."""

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


def _bearer_headers(
    bearer_token: str,
    extra_headers: Optional[dict[str, str]] = None,
) -> dict[str, str]:
    headers: dict[str, str] = {"Authorization": f"Bearer {bearer_token}"}
    if extra_headers:
        headers.update(extra_headers)
    return headers


class BearerHttpClient:
    """Sync HTTP client using Keycloak bearer token only (no X-API-KEY).

    Designed for auxiliary services (token-service, transaction-service)
    that do not accept the B2B API key header.  Accepts absolute URLs.
    """

    def __init__(
        self,
        client: httpx.Client,
        bearer_token: BearerTokenSource,
    ) -> None:
        self._client = client
        self._bearer_token_source = bearer_token

    @property
    def bearer_token(self) -> str:
        """Resolve the current bearer token."""
        if callable(self._bearer_token_source):
            return self._bearer_token_source()
        return self._bearer_token_source

    def request(  # noqa: WPS211
        self,
        method: str,
        url: str,
        *,
        response_model: type[ModelT],
        query_params: QueryParams = None,
        headers: Optional[dict[str, str]] = None,
    ) -> ModelT:
        """Send an HTTP request and return the deserialized response.

        Args:
            method: HTTP method (GET, POST, etc.).
            url: Absolute URL for the request.
            response_model: Pydantic model class to deserialize into.
            query_params: Query parameters.
            headers: Extra headers merged with the Authorization header.

        Returns:
            Deserialized response as the specified Pydantic model.

        Raises:
            SmartbrokerApiError: On any HTTP error response.
        """
        logger.debug(_LOG_REQUEST, method, url)
        merged = _bearer_headers(self.bearer_token, headers)
        response = self._client.request(
            method,
            url,
            headers=merged,
            params=query_params,
        )
        logger.debug(_LOG_RESPONSE, method, url, response.status_code)
        if response.is_error:
            raise_for_error_response(response)
        return deserialize(response, response_model)

    def request_list(
        self,
        method: str,
        url: str,
        *,
        response_model: type[ModelT],
        query_params: QueryParams = None,
        headers: Optional[dict[str, str]] = None,
    ) -> list[ModelT]:
        """Send an HTTP request and return a deserialized list of models.

        Args:
            method: HTTP method.
            url: Absolute URL for the request.
            response_model: Pydantic model class for each list item.
            query_params: Query parameters.
            headers: Extra headers merged with the Authorization header.

        Returns:
            List of deserialized Pydantic models.

        Raises:
            SmartbrokerApiError: On any HTTP error response.
        """
        logger.debug(_LOG_REQUEST, method, url)
        merged = _bearer_headers(self.bearer_token, headers)
        response = self._client.request(
            method,
            url,
            headers=merged,
            params=query_params,
        )
        logger.debug(_LOG_RESPONSE, method, url, response.status_code)
        if response.is_error:
            raise_for_error_response(response)
        return deserialize_list(response, response_model)


class AsyncBearerHttpClient:
    """Async HTTP client using Keycloak bearer token only (no X-API-KEY).

    Async counterpart to :class:`BearerHttpClient`.
    """

    def __init__(
        self,
        client: httpx.AsyncClient,
        bearer_token: AsyncBearerTokenSource,
    ) -> None:
        self._client = client
        self._bearer_token_source = bearer_token

    async def request(  # noqa: WPS211
        self,
        method: str,
        url: str,
        *,
        response_model: type[ModelT],
        query_params: QueryParams = None,
        headers: Optional[dict[str, str]] = None,
    ) -> ModelT:
        """Send an async HTTP request and return the deserialized response.

        Args:
            method: HTTP method (GET, POST, etc.).
            url: Absolute URL for the request.
            response_model: Pydantic model class to deserialize into.
            query_params: Query parameters.
            headers: Extra headers merged with the Authorization header.

        Returns:
            Deserialized response as the specified Pydantic model.

        Raises:
            SmartbrokerApiError: On any HTTP error response.
        """
        logger.debug(_LOG_REQUEST, method, url)
        bearer = await self._resolve_bearer_token()
        merged = _bearer_headers(bearer, headers)
        response = await self._client.request(
            method,
            url,
            headers=merged,
            params=query_params,
        )
        logger.debug(_LOG_RESPONSE, method, url, response.status_code)
        if response.is_error:
            raise_for_error_response(response)
        return deserialize(response, response_model)

    async def request_list(
        self,
        method: str,
        url: str,
        *,
        response_model: type[ModelT],
        query_params: QueryParams = None,
        headers: Optional[dict[str, str]] = None,
    ) -> list[ModelT]:
        """Send an async HTTP request and return a deserialized list.

        Args:
            method: HTTP method.
            url: Absolute URL for the request.
            response_model: Pydantic model class for each list item.
            query_params: Query parameters.
            headers: Extra headers merged with the Authorization header.

        Returns:
            List of deserialized Pydantic models.

        Raises:
            SmartbrokerApiError: On any HTTP error response.
        """
        logger.debug(_LOG_REQUEST, method, url)
        bearer = await self._resolve_bearer_token()
        merged = _bearer_headers(bearer, headers)
        response = await self._client.request(
            method,
            url,
            headers=merged,
            params=query_params,
        )
        logger.debug(_LOG_RESPONSE, method, url, response.status_code)
        if response.is_error:
            raise_for_error_response(response)
        return deserialize_list(response, response_model)

    async def _resolve_bearer_token(self) -> str:
        """Resolve bearer token, awaiting if the source is a coroutine."""
        if callable(self._bearer_token_source):
            token = self._bearer_token_source()
            if inspect.isawaitable(token):
                return await token
            return token
        return self._bearer_token_source
