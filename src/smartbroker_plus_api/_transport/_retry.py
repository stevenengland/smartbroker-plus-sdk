"""Retry transport clients with exponential backoff."""

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Optional

import httpx

from smartbroker_plus_api._exceptions import RetryExhaustedError, ServerError
from smartbroker_plus_api._transport._http_client import (
    AsyncHttpClient,
    HttpClient,
    ModelT,
)
from smartbroker_plus_api._transport._response import QueryParams

logger = logging.getLogger(__name__)

_RETRYABLE_EXCEPTIONS = (ServerError, httpx.ConnectError, httpx.TimeoutException)


@dataclass(frozen=True)
class RetryPolicy:
    """Configuration for retry behavior with exponential backoff.

    Args:
        max_retries: Maximum number of retry attempts after the initial request.
        base_delay: Initial delay in seconds before the first retry.
        max_delay: Upper bound for the backoff delay in seconds.
    """

    max_retries: int = 3
    base_delay: float = 1.0
    max_delay: float = 60.0


def _backoff_delay(policy: RetryPolicy, attempt: int) -> float:
    """Calculate the backoff delay for the given attempt number."""
    return min(policy.base_delay * (2**attempt), policy.max_delay)


class RetryHttpClient:
    """Sync HTTP client with automatic retry on transient failures.

    Wraps an :class:`HttpClient` and retries requests that fail with
    server errors, connection errors, or timeouts using exponential
    backoff.
    """

    def __init__(self, client: HttpClient, policy: RetryPolicy) -> None:
        self._client = client
        self._policy = policy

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
        """Send a request with automatic retries on transient failures.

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
            RetryExhaustedError: When all retry attempts have been exhausted.
            SmartbrokerApiError: On non-retryable HTTP errors.
        """
        last_exception: Exception | None = None
        attempt = 0
        max_attempts = self._policy.max_retries + 1
        while attempt < max_attempts:
            try:
                return self._client.request(
                    method,
                    path,
                    response_model=response_model,
                    json_body=json_body,
                    query_params=query_params,
                    headers=headers,
                )
            except _RETRYABLE_EXCEPTIONS as exc:
                last_exception = exc
                if attempt < self._policy.max_retries:
                    delay = _backoff_delay(self._policy, attempt)
                    logger.warning(
                        "Retry %d/%d after %.1fs for %s %s (%s)",
                        attempt + 1,
                        self._policy.max_retries,
                        delay,
                        method,
                        path,
                        type(exc).__name__,
                    )
                    time.sleep(delay)
            attempt += 1

        raise RetryExhaustedError(
            f"All {self._policy.max_retries} retries exhausted"
        ) from last_exception


class AsyncRetryHttpClient:
    """Async HTTP client with automatic retry on transient failures.

    Wraps an :class:`AsyncHttpClient` and retries requests that fail
    with server errors, connection errors, or timeouts using exponential
    backoff.
    """

    def __init__(self, client: AsyncHttpClient, policy: RetryPolicy) -> None:
        self._client = client
        self._policy = policy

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
        """Send an async request with automatic retries on transient failures.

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
            RetryExhaustedError: When all retry attempts have been exhausted.
            SmartbrokerApiError: On non-retryable HTTP errors.
        """
        last_exception: Exception | None = None
        attempt = 0
        max_attempts = self._policy.max_retries + 1
        while attempt < max_attempts:
            try:
                return await self._client.request(
                    method,
                    path,
                    response_model=response_model,
                    json_body=json_body,
                    query_params=query_params,
                    headers=headers,
                )
            except _RETRYABLE_EXCEPTIONS as exc:
                last_exception = exc
                if attempt < self._policy.max_retries:
                    delay = _backoff_delay(self._policy, attempt)
                    logger.warning(
                        "Retry %d/%d after %.1fs for %s %s (%s)",
                        attempt + 1,
                        self._policy.max_retries,
                        delay,
                        method,
                        path,
                        type(exc).__name__,
                    )
                    await asyncio.sleep(delay)
            attempt += 1

        raise RetryExhaustedError(
            f"All {self._policy.max_retries} retries exhausted"
        ) from last_exception
