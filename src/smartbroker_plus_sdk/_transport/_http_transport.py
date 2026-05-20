"""Unified sync and async HTTP transport with pluggable auth and built-in retry."""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Optional, TypeVar

import httpx

from smartbroker_plus_sdk._exceptions import RetryExhaustedError, ServerError
from smartbroker_plus_sdk._error_mapping import exception_for_response
from smartbroker_plus_sdk._transport._auth_policy import AsyncAuthPolicy, AuthPolicy
from smartbroker_plus_sdk._transport._response import (
    ModelT,
    QueryParams,
    deserialize,
    deserialize_list,
)
from smartbroker_plus_sdk._transport._retry import RetryPolicy

logger = logging.getLogger(__name__)

_LOG_REQUEST = "HTTP %s %s"
_LOG_RESPONSE = "HTTP %s %s -> %d (%d ms)"
_LOG_RETRY = "retry %d/%d after %d ms (%s)"
_LOG_RETRY_EXHAUSTED = "retry exhausted for %s %s after %d attempts"

_RETRYABLE_EXCEPTIONS = (ServerError, httpx.ConnectError, httpx.TimeoutException)
_SAFE_METHODS = frozenset(("GET", "HEAD", "OPTIONS"))
_Ret = TypeVar("_Ret")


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
        return self._run_with_retry(
            method,
            path,
            lambda: self._attempt(
                method,
                path,
                response_model=response_model,
                json_body=json_body,
                query_params=query_params,
                headers=headers,
            ),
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
        return self._run_with_retry(
            method,
            path,
            lambda: self._attempt_list(
                method,
                path,
                response_model=response_model,
                query_params=query_params,
                headers=headers,
            ),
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
        if method not in _SAFE_METHODS:
            self._attempt_void(method, path, headers=headers)
            return
        self._run_with_retry(
            method, path, lambda: self._attempt_void(method, path, headers=headers)
        )

    def request_raw(
        self,
        method: str,
        path: str,
        *,
        headers: Optional[dict[str, str]] = None,
        json_body: Optional[object] = None,
    ) -> httpx.Response:
        """Send a raw HTTP request, returning the response without error-checking.

        Applies the auth policy and dispatches the request. The caller is
        responsible for inspecting the status code and raising exceptions.
        No retry logic is applied.

        Args:
            method: HTTP method (GET, POST, etc.).
            path: URL path relative to the base URL.
            headers: Extra headers merged before auth policy is applied.
            json_body: Optional JSON-serializable request body.

        Returns:
            The raw ``httpx.Response``.
        """
        return self._dispatch(method, path, headers, json_body=json_body)

    def _dispatch(
        self,
        method: str,
        path: str,
        extra_headers: Optional[dict[str, str]],
        json_body: Optional[object] = None,
        query_params: QueryParams = None,
    ) -> httpx.Response:
        built: dict[str, str] = dict(extra_headers or {})
        self._auth.apply(built)
        logger.debug(_LOG_REQUEST, method, path)
        start = time.perf_counter()
        response = self._client.request(
            method, path, headers=built, json=json_body, params=query_params
        )
        elapsed_ms = round((time.perf_counter() - start) * 1000)
        logger.debug(
            _LOG_RESPONSE,
            method,
            response.request.url.path,
            response.status_code,
            elapsed_ms,
        )
        return response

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
        response = self._dispatch(
            method, path, headers, json_body=json_body, query_params=query_params
        )
        if response.is_error:
            raise exception_for_response(response)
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
        response = self._dispatch(method, path, headers, query_params=query_params)
        if response.is_error:
            raise exception_for_response(response)
        return deserialize_list(response, response_model)

    def _attempt_void(
        self,
        method: str,
        path: str,
        *,
        headers: Optional[dict[str, str]],
    ) -> None:
        response = self._dispatch(method, path, headers)
        if response.is_error:
            raise exception_for_response(response)

    def _run_with_retry(self, method: str, path: str, fn: Callable[[], _Ret]) -> _Ret:
        last_exc: Exception | None = None
        for attempt in range(self._retry_policy.max_retries + 1):
            try:
                return fn()
            except _RETRYABLE_EXCEPTIONS as exc:
                last_exc = exc
                if attempt < self._retry_policy.max_retries:
                    delay = _backoff_delay(self._retry_policy, attempt)
                    logger.warning(
                        _LOG_RETRY,
                        attempt + 1,
                        self._retry_policy.max_retries,
                        round(delay * 1000),
                        type(exc).__name__,
                    )
                    time.sleep(delay)
        logger.warning(
            _LOG_RETRY_EXHAUSTED,
            method,
            path,
            self._retry_policy.max_retries + 1,
        )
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
        return await self._arun_with_retry(  # noqa: WPS476
            method,
            path,
            lambda: self._attempt(
                method,
                path,
                response_model=response_model,
                json_body=json_body,
                query_params=query_params,
                headers=headers,
            ),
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
        return await self._arun_with_retry(  # noqa: WPS476
            method,
            path,
            lambda: self._attempt_list(
                method,
                path,
                response_model=response_model,
                query_params=query_params,
                headers=headers,
            ),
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
        if method not in _SAFE_METHODS:
            await self._attempt_void(method, path, headers=headers)
            return
        await self._arun_with_retry(
            method, path, lambda: self._attempt_void(method, path, headers=headers)
        )

    async def request_raw(
        self,
        method: str,
        path: str,
        *,
        headers: Optional[dict[str, str]] = None,
        json_body: Optional[object] = None,
    ) -> httpx.Response:
        """Send a raw async HTTP request, returning the response without error-checking.

        Applies the auth policy and dispatches the request. The caller is
        responsible for inspecting the status code and raising exceptions.
        No retry logic is applied.

        Args:
            method: HTTP method (GET, POST, etc.).
            path: URL path relative to the base URL.
            headers: Extra headers merged before auth policy is applied.
            json_body: Optional JSON-serializable request body.

        Returns:
            The raw ``httpx.Response``.
        """
        return await self._dispatch(method, path, headers, json_body=json_body)

    async def _dispatch(
        self,
        method: str,
        path: str,
        extra_headers: Optional[dict[str, str]],
        json_body: Optional[object] = None,
        query_params: QueryParams = None,
    ) -> httpx.Response:
        built: dict[str, str] = dict(extra_headers or {})
        await self._auth.apply(built)
        logger.debug(_LOG_REQUEST, method, path)
        start = time.perf_counter()
        response = await self._client.request(
            method, path, headers=built, json=json_body, params=query_params
        )
        elapsed_ms = round((time.perf_counter() - start) * 1000)
        logger.debug(
            _LOG_RESPONSE,
            method,
            response.request.url.path,
            response.status_code,
            elapsed_ms,
        )
        return response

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
        response = await self._dispatch(
            method, path, headers, json_body=json_body, query_params=query_params
        )
        if response.is_error:
            raise exception_for_response(response)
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
        response = await self._dispatch(
            method, path, headers, query_params=query_params
        )
        if response.is_error:
            raise exception_for_response(response)
        return deserialize_list(response, response_model)

    async def _attempt_void(
        self,
        method: str,
        path: str,
        *,
        headers: Optional[dict[str, str]],
    ) -> None:
        response = await self._dispatch(method, path, headers)
        if response.is_error:
            raise exception_for_response(response)

    async def _arun_with_retry(
        self, method: str, path: str, fn: Callable[[], Awaitable[_Ret]]
    ) -> _Ret:
        last_exc: Exception | None = None
        for attempt in range(self._retry_policy.max_retries + 1):
            try:
                return await fn()  # noqa: WPS476
            except _RETRYABLE_EXCEPTIONS as exc:
                last_exc = exc
                if attempt < self._retry_policy.max_retries:
                    delay = _backoff_delay(self._retry_policy, attempt)
                    logger.warning(
                        _LOG_RETRY,
                        attempt + 1,
                        self._retry_policy.max_retries,
                        round(delay * 1000),
                        type(exc).__name__,
                    )
                    await asyncio.sleep(delay)  # noqa: WPS476
        logger.warning(
            _LOG_RETRY_EXHAUSTED,
            method,
            path,
            self._retry_policy.max_retries + 1,
        )
        raise RetryExhaustedError(
            f"All {self._retry_policy.max_retries} retries exhausted"
        ) from last_exc
