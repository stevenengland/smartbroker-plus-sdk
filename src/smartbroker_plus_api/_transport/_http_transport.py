"""Unified sync and async HTTP transport with pluggable auth and built-in retry."""

import asyncio
import logging
import time
from typing import Optional

import httpx

from smartbroker_plus_api._exceptions import RetryExhaustedError, ServerError
from smartbroker_plus_api._transport._auth_policy import AsyncAuthPolicy, AuthPolicy
from smartbroker_plus_api._transport._response import (
    ModelT,
    QueryParams,
    deserialize,
    deserialize_list,
    raise_for_error_response,
)
from smartbroker_plus_api._transport._retry import RetryPolicy

logger = logging.getLogger(__name__)

_LOG_REQUEST = "HTTP %s %s"
_LOG_RESPONSE = "HTTP %s %s -> %d"
_LOG_RETRY = "Retry %d/%d after %.1fs for %s %s (%s)"

_RETRYABLE_EXCEPTIONS = (ServerError, httpx.ConnectError, httpx.TimeoutException)
_SAFE_METHODS = frozenset(("GET", "HEAD", "OPTIONS"))


def _backoff_delay(policy: RetryPolicy, attempt: int) -> float:
    """Calculate the exponential backoff delay for the given attempt number."""
    return min(policy.base_delay * (2**attempt), policy.max_delay)


class HttpTransport:
    """Sync HTTP transport for the Smartbroker+ API.

    Wraps ``httpx.Client`` with pluggable auth policy and optional
    exponential-backoff retry for safe HTTP methods.
    """

    def __init__(
        self,
        client: httpx.Client,
        auth: AuthPolicy,
        retry_policy: Optional[RetryPolicy] = None,
    ) -> None:
        self._client = client
        self._auth = auth
        self._retry_policy = retry_policy or RetryPolicy()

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

        Retries automatically on transient failures for safe HTTP methods.

        Args:
            method: HTTP method (GET, POST, etc.).
            path: URL path relative to the base URL.
            response_model: Pydantic model class to deserialize into.
            json_body: JSON-serializable request body.
            query_params: Query parameters.
            headers: Extra headers merged before auth policy is applied.

        Returns:
            Deserialized response as the specified Pydantic model.

        Raises:
            RetryExhaustedError: When all retries for a safe method are spent.
            SmartbrokerApiError: On any non-retryable HTTP error.
        """
        if method not in _SAFE_METHODS:
            return self._attempt(
                method,
                path,
                response_model=response_model,
                json_body=json_body,
                query_params=query_params,
                headers=headers,
            )
        return self._retry(
            method,
            path,
            response_model=response_model,
            json_body=json_body,
            query_params=query_params,
            headers=headers,
        )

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
            method: HTTP method (GET, etc.).
            path: URL path relative to the base URL.
            response_model: Pydantic model class for each list item.
            query_params: Query parameters.
            headers: Extra headers merged before auth policy is applied.

        Returns:
            List of deserialized Pydantic models.

        Raises:
            RetryExhaustedError: When all retries for a safe method are spent.
            SmartbrokerApiError: On any non-retryable HTTP error.
        """
        if method not in _SAFE_METHODS:
            return self._attempt_list(
                method,
                path,
                response_model=response_model,
                query_params=query_params,
                headers=headers,
            )
        return self._retry_list(
            method,
            path,
            response_model=response_model,
            query_params=query_params,
            headers=headers,
        )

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
            headers: Extra headers merged before auth policy is applied.

        Raises:
            SmartbrokerApiError: On any HTTP error response.
        """
        logger.debug(_LOG_REQUEST, method, path)
        merged = self._build_headers(headers)
        response = self._client.request(
            method, path, headers=merged, json=None, params=None
        )
        logger.debug(_LOG_RESPONSE, method, path, response.status_code)
        if response.is_error:
            raise_for_error_response(response)

    def _build_headers(self, extra: Optional[dict[str, str]]) -> dict[str, str]:
        headers: dict[str, str] = dict(extra or {})
        self._auth.apply(headers)
        return headers

    def _attempt(  # noqa: WPS211
        self,
        method: str,
        path: str,
        *,
        response_model: type[ModelT],
        json_body: Optional[object],
        query_params: QueryParams,
        headers: Optional[dict[str, str]],
    ) -> ModelT:
        merged = self._build_headers(headers)
        logger.debug(_LOG_REQUEST, method, path)
        response = self._client.request(
            method, path, headers=merged, json=json_body, params=query_params
        )
        logger.debug(_LOG_RESPONSE, method, path, response.status_code)
        if response.is_error:
            raise_for_error_response(response)
        return deserialize(response, response_model)

    def _attempt_list(
        self,
        method: str,
        path: str,
        *,
        response_model: type[ModelT],
        query_params: QueryParams,
        headers: Optional[dict[str, str]],
    ) -> list[ModelT]:
        merged = self._build_headers(headers)
        logger.debug(_LOG_REQUEST, method, path)
        response = self._client.request(
            method, path, headers=merged, json=None, params=query_params
        )
        logger.debug(_LOG_RESPONSE, method, path, response.status_code)
        if response.is_error:
            raise_for_error_response(response)
        return deserialize_list(response, response_model)

    def _retry(  # noqa: WPS211
        self,
        method: str,
        path: str,
        *,
        response_model: type[ModelT],
        json_body: Optional[object],
        query_params: QueryParams,
        headers: Optional[dict[str, str]],
    ) -> ModelT:
        last_exc: Exception | None = None
        for attempt in range(self._retry_policy.max_retries + 1):
            try:
                return self._attempt(
                    method,
                    path,
                    response_model=response_model,
                    json_body=json_body,
                    query_params=query_params,
                    headers=headers,
                )
            except _RETRYABLE_EXCEPTIONS as exc:
                last_exc = exc
                if attempt < self._retry_policy.max_retries:
                    delay = _backoff_delay(self._retry_policy, attempt)
                    logger.warning(
                        _LOG_RETRY,
                        attempt + 1,
                        self._retry_policy.max_retries,
                        delay,
                        method,
                        path,
                        type(exc).__name__,
                    )
                    time.sleep(delay)
        raise RetryExhaustedError(
            f"All {self._retry_policy.max_retries} retries exhausted"
        ) from last_exc

    def _retry_list(
        self,
        method: str,
        path: str,
        *,
        response_model: type[ModelT],
        query_params: QueryParams,
        headers: Optional[dict[str, str]],
    ) -> list[ModelT]:
        last_exc: Exception | None = None
        for attempt in range(self._retry_policy.max_retries + 1):
            try:
                return self._attempt_list(
                    method,
                    path,
                    response_model=response_model,
                    query_params=query_params,
                    headers=headers,
                )
            except _RETRYABLE_EXCEPTIONS as exc:
                last_exc = exc
                if attempt < self._retry_policy.max_retries:
                    delay = _backoff_delay(self._retry_policy, attempt)
                    logger.warning(
                        _LOG_RETRY,
                        attempt + 1,
                        self._retry_policy.max_retries,
                        delay,
                        method,
                        path,
                        type(exc).__name__,
                    )
                    time.sleep(delay)
        raise RetryExhaustedError(
            f"All {self._retry_policy.max_retries} retries exhausted"
        ) from last_exc


class AsyncHttpTransport:
    """Async HTTP transport for the Smartbroker+ API.

    Async counterpart to :class:`HttpTransport`, wrapping
    ``httpx.AsyncClient`` with pluggable auth policy and built-in
    exponential-backoff retry for safe HTTP methods.
    """

    def __init__(
        self,
        client: httpx.AsyncClient,
        auth: AsyncAuthPolicy,
        retry_policy: Optional[RetryPolicy] = None,
    ) -> None:
        self._client = client
        self._auth = auth
        self._retry_policy = retry_policy or RetryPolicy()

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

        Retries automatically on transient failures for safe HTTP methods.

        Args:
            method: HTTP method (GET, POST, etc.).
            path: URL path relative to the base URL.
            response_model: Pydantic model class to deserialize into.
            json_body: JSON-serializable request body.
            query_params: Query parameters.
            headers: Extra headers merged before auth policy is applied.

        Returns:
            Deserialized response as the specified Pydantic model.

        Raises:
            RetryExhaustedError: When all retries for a safe method are spent.
            SmartbrokerApiError: On any non-retryable HTTP error.
        """
        if method not in _SAFE_METHODS:
            return await self._attempt(
                method,
                path,
                response_model=response_model,
                json_body=json_body,
                query_params=query_params,
                headers=headers,
            )
        return await self._retry(
            method,
            path,
            response_model=response_model,
            json_body=json_body,
            query_params=query_params,
            headers=headers,
        )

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
            method: HTTP method (GET, etc.).
            path: URL path relative to the base URL.
            response_model: Pydantic model class for each list item.
            query_params: Query parameters.
            headers: Extra headers merged before auth policy is applied.

        Returns:
            List of deserialized Pydantic models.

        Raises:
            RetryExhaustedError: When all retries for a safe method are spent.
            SmartbrokerApiError: On any non-retryable HTTP error.
        """
        if method not in _SAFE_METHODS:
            return await self._attempt_list(
                method,
                path,
                response_model=response_model,
                query_params=query_params,
                headers=headers,
            )
        return await self._retry_list(
            method,
            path,
            response_model=response_model,
            query_params=query_params,
            headers=headers,
        )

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
            headers: Extra headers merged before auth policy is applied.

        Raises:
            SmartbrokerApiError: On any HTTP error response.
        """
        merged = await self._build_headers(headers)
        logger.debug(_LOG_REQUEST, method, path)
        response = await self._client.request(
            method, path, headers=merged, json=None, params=None
        )
        logger.debug(_LOG_RESPONSE, method, path, response.status_code)
        if response.is_error:
            raise_for_error_response(response)

    async def _build_headers(self, extra: Optional[dict[str, str]]) -> dict[str, str]:
        headers: dict[str, str] = dict(extra or {})
        await self._auth.apply(headers)
        return headers

    async def _attempt(  # noqa: WPS211
        self,
        method: str,
        path: str,
        *,
        response_model: type[ModelT],
        json_body: Optional[object],
        query_params: QueryParams,
        headers: Optional[dict[str, str]],
    ) -> ModelT:
        merged = await self._build_headers(headers)
        logger.debug(_LOG_REQUEST, method, path)
        response = await self._client.request(
            method, path, headers=merged, json=json_body, params=query_params
        )
        logger.debug(_LOG_RESPONSE, method, path, response.status_code)
        if response.is_error:
            raise_for_error_response(response)
        return deserialize(response, response_model)

    async def _attempt_list(
        self,
        method: str,
        path: str,
        *,
        response_model: type[ModelT],
        query_params: QueryParams,
        headers: Optional[dict[str, str]],
    ) -> list[ModelT]:
        merged = await self._build_headers(headers)
        logger.debug(_LOG_REQUEST, method, path)
        response = await self._client.request(
            method, path, headers=merged, json=None, params=query_params
        )
        logger.debug(_LOG_RESPONSE, method, path, response.status_code)
        if response.is_error:
            raise_for_error_response(response)
        return deserialize_list(response, response_model)

    async def _retry(  # noqa: WPS211
        self,
        method: str,
        path: str,
        *,
        response_model: type[ModelT],
        json_body: Optional[object],
        query_params: QueryParams,
        headers: Optional[dict[str, str]],
    ) -> ModelT:
        last_exc: Exception | None = None
        for attempt in range(self._retry_policy.max_retries + 1):
            try:
                return await self._attempt(  # noqa: WPS476
                    method,
                    path,
                    response_model=response_model,
                    json_body=json_body,
                    query_params=query_params,
                    headers=headers,
                )
            except _RETRYABLE_EXCEPTIONS as exc:
                last_exc = exc
                if attempt < self._retry_policy.max_retries:
                    delay = _backoff_delay(self._retry_policy, attempt)
                    logger.warning(
                        _LOG_RETRY,
                        attempt + 1,
                        self._retry_policy.max_retries,
                        delay,
                        method,
                        path,
                        type(exc).__name__,
                    )
                    await asyncio.sleep(delay)  # noqa: WPS476
        raise RetryExhaustedError(
            f"All {self._retry_policy.max_retries} retries exhausted"
        ) from last_exc

    async def _retry_list(
        self,
        method: str,
        path: str,
        *,
        response_model: type[ModelT],
        query_params: QueryParams,
        headers: Optional[dict[str, str]],
    ) -> list[ModelT]:
        last_exc: Exception | None = None
        for attempt in range(self._retry_policy.max_retries + 1):
            try:
                return await self._attempt_list(  # noqa: WPS476
                    method,
                    path,
                    response_model=response_model,
                    query_params=query_params,
                    headers=headers,
                )
            except _RETRYABLE_EXCEPTIONS as exc:
                last_exc = exc
                if attempt < self._retry_policy.max_retries:
                    delay = _backoff_delay(self._retry_policy, attempt)
                    logger.warning(
                        _LOG_RETRY,
                        attempt + 1,
                        self._retry_policy.max_retries,
                        delay,
                        method,
                        path,
                        type(exc).__name__,
                    )
                    await asyncio.sleep(delay)  # noqa: WPS476
        raise RetryExhaustedError(
            f"All {self._retry_policy.max_retries} retries exhausted"
        ) from last_exc
