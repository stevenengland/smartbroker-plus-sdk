"""Unified sync and async HTTP transport with pluggable auth and built-in retry."""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from typing import Optional, TypeVar

import httpx

from smartbroker_plus_sdk._exceptions import (
    NetworkError,
    RetryExhaustedError,
    ServerError,
    SmartbrokerApiError,
)
from smartbroker_plus_sdk._error_mapping import exception_for_response
from smartbroker_plus_sdk._transport._auth_policy import AsyncAuthPolicy, AuthPolicy
from smartbroker_plus_sdk._transport._path_redaction import redact_path
from smartbroker_plus_sdk._transport._response import (
    ModelT,
    QueryParams,
    deserialize,
    deserialize_list,
)
from smartbroker_plus_sdk._transport._translation import translating

logger = logging.getLogger(__name__)

_LOG_REQUEST = "HTTP %s %s"
_LOG_RESPONSE = "HTTP %s %s -> %d (%d ms)"
_LOG_RETRY = "retry %d/%d after %d ms (%s)"
_LOG_RETRY_EXHAUSTED = "retry exhausted for %s %s after %d attempts"

_RETRYABLE_EXCEPTIONS = (ServerError, NetworkError)
_SAFE_METHODS = frozenset(("GET",))
_MAX_RETRIES = 3
_BASE_DELAY_SECONDS = 1.0
_Ret = TypeVar("_Ret")


def _backoff_delay(attempt: int) -> float:
    """Calculate the exponential backoff delay for the given attempt number."""
    return _BASE_DELAY_SECONDS * (2**attempt)


def _should_retry(exc: Exception) -> bool:
    """Whether a caught retryable-class exception is worth replaying.

    Args:
        exc: The exception the retry wrapper caught.

    Returns:
        False only for a transport failure classified as deterministic.
    """
    return exc.retryable if isinstance(exc, NetworkError) else True


def _log_retry(attempt: int, delay: float, exc: Exception) -> None:
    """Announce the pause before the next attempt."""
    logger.warning(
        _LOG_RETRY,
        attempt + 1,
        _MAX_RETRIES,
        round(delay * 1000),
        type(exc).__name__,
    )


def _log_request(method: str, path: str) -> None:
    """Announce a request by its redacted endpoint shape."""
    if logger.isEnabledFor(logging.DEBUG):
        logger.debug(_LOG_REQUEST, method, redact_path(path))


def _log_response(method: str, response: httpx.Response, elapsed_ms: int) -> None:
    """Report a response's status and latency against its redacted path."""
    if logger.isEnabledFor(logging.DEBUG):
        logger.debug(
            _LOG_RESPONSE,
            method,
            redact_path(response.request.url.path),
            response.status_code,
            elapsed_ms,
        )


def _exhausted(
    method: str, path: str, final: SmartbrokerApiError
) -> RetryExhaustedError:
    """Report the spent retry budget and build the error that says so.

    Args:
        method: HTTP method of the request.
        path: URL path of the request.
        final: The failure the final attempt raised.

    Returns:
        The exhaustion error carrying ``final`` as its ``last_error``.
    """
    logger.warning(_LOG_RETRY_EXHAUSTED, method, redact_path(path), _MAX_RETRIES + 1)
    return RetryExhaustedError(
        f"All {_MAX_RETRIES} retries exhausted", last_error=final
    )


def _give_up_unless_replayable(
    method: str, path: str, attempt: int, exc: SmartbrokerApiError
) -> None:
    """Raise the error a failed attempt ends the request with, if it ends it.

    Args:
        method: HTTP method of the request.
        path: URL path of the request.
        attempt: Zero-based index of the attempt that just failed.
        exc: The failure that attempt raised.

    Raises:
        SmartbrokerApiError: ``exc`` itself, for an unsafe method or a failure
            replaying cannot help.
        RetryExhaustedError: When the failed attempt was the last one.
    """
    if method not in _SAFE_METHODS or not _should_retry(exc):
        raise exc
    if attempt == _MAX_RETRIES:
        raise _exhausted(method, path, exc) from exc


def _pause_before_retry(
    method: str, path: str, attempt: int, exc: SmartbrokerApiError
) -> None:
    """Back off before the next attempt, or give up on this failure.

    Args:
        method: HTTP method of the request.
        path: URL path of the request.
        attempt: Zero-based index of the attempt that just failed.
        exc: The failure that attempt raised.
    """
    _give_up_unless_replayable(method, path, attempt, exc)
    delay = _backoff_delay(attempt)
    _log_retry(attempt, delay, exc)
    time.sleep(delay)


async def _apause_before_retry(
    method: str, path: str, attempt: int, exc: SmartbrokerApiError
) -> None:
    """Await the backoff before the next attempt, or give up on this failure.

    Args:
        method: HTTP method of the request.
        path: URL path of the request.
        attempt: Zero-based index of the attempt that just failed.
        exc: The failure that attempt raised.
    """
    _give_up_unless_replayable(method, path, attempt, exc)
    delay = _backoff_delay(attempt)
    _log_retry(attempt, delay, exc)
    await asyncio.sleep(delay)


def _authorize(
    auth: AuthPolicy,
    method: str,
    path: str,
) -> dict[str, str]:
    """Resolve the headers one attempt sends, auth applied.

    Args:
        auth: The auth policy to apply.
        method: HTTP method of the request.
        path: URL path of the request.

    Returns:
        A fresh header dict; the policy mutates it in place.
    """
    built: dict[str, str] = {}
    with translating(method, path):
        auth.apply(built)
    return built


async def _aauthorize(
    auth: AsyncAuthPolicy,
    method: str,
    path: str,
) -> dict[str, str]:
    """Await the headers one attempt sends, auth applied.

    Args:
        auth: The auth policy to apply.
        method: HTTP method of the request.
        path: URL path of the request.

    Returns:
        A fresh header dict; the policy mutates it in place.
    """
    built: dict[str, str] = {}
    with translating(method, path):
        await auth.apply(built)
    return built


class HttpTransport:
    """Sync HTTP transport for the Smartbroker+ API.

    Wraps ``httpx.Client`` with pluggable auth policy and
    exponential-backoff retry for safe HTTP methods.
    """

    def __init__(
        self,
        client: httpx.Client,
        auth: AuthPolicy,
    ) -> None:
        self._client = client
        self._auth = auth

    def request(  # noqa: WPS211
        self,
        method: str,
        path: str,
        *,
        response_model: type[ModelT],
        json_body: Optional[object] = None,
        query_params: QueryParams = None,
    ) -> ModelT:
        """Send an HTTP request and return the deserialized response.

        Retries automatically on transient failures for safe HTTP methods.

        Args:
            method: HTTP method (GET, POST, etc.).
            path: URL path relative to the base URL.
            response_model: Pydantic model class to deserialize into.
            json_body: JSON-serializable request body.
            query_params: Query parameters.

        Returns:
            Deserialized response as the specified Pydantic model.

        Raises:
            RetryExhaustedError: When all retries for a safe method are spent.
            SmartbrokerApiError: On any non-retryable HTTP error.
        """
        return self._run_with_retry(
            method,
            path,
            lambda authorized: self._attempt(
                method,
                path,
                response_model=response_model,
                json_body=json_body,
                query_params=query_params,
                authorized=authorized,
            ),
        )

    def request_list(
        self,
        method: str,
        path: str,
        *,
        response_model: type[ModelT],
    ) -> list[ModelT]:
        """Send an HTTP request and return a deserialized list of models.

        Args:
            method: HTTP method (GET, etc.).
            path: URL path relative to the base URL.
            response_model: Pydantic model class for each list item.

        Returns:
            List of deserialized Pydantic models.

        Raises:
            RetryExhaustedError: When all retries for a safe method are spent.
            SmartbrokerApiError: On any non-retryable HTTP error.
        """
        return self._run_with_retry(
            method,
            path,
            lambda authorized: self._attempt_list(
                method,
                path,
                response_model=response_model,
                authorized=authorized,
            ),
        )

    def request_void(
        self,
        method: str,
        path: str,
    ) -> None:
        """Send an HTTP request that expects no response body.

        Args:
            method: HTTP method (DELETE, etc.).
            path: URL path relative to the base URL.

        Raises:
            SmartbrokerApiError: On any HTTP error response.
        """
        self._run_with_retry(
            method,
            path,
            lambda authorized: self._attempt_void(method, path, authorized=authorized),
        )

    def _send(
        self,
        method: str,
        path: str,
        authorized: dict[str, str],
        json_body: Optional[object] = None,
        query_params: QueryParams = None,
    ) -> httpx.Response:
        _log_request(method, path)
        with translating(method, path):
            start = time.perf_counter()
            response = self._client.request(
                method, path, headers=authorized, json=json_body, params=query_params
            )
        elapsed_ms = round((time.perf_counter() - start) * 1000)
        _log_response(method, response, elapsed_ms)
        return response

    def _attempt(  # noqa: WPS211
        self,
        method: str,
        path: str,
        *,
        response_model: type[ModelT],
        json_body: Optional[object],
        query_params: QueryParams,
        authorized: dict[str, str],
    ) -> ModelT:
        response = self._send(
            method, path, authorized, json_body=json_body, query_params=query_params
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
        authorized: dict[str, str],
    ) -> list[ModelT]:
        response = self._send(method, path, authorized)
        if response.is_error:
            raise exception_for_response(response)
        return deserialize_list(response, response_model)

    def _attempt_void(
        self,
        method: str,
        path: str,
        *,
        authorized: dict[str, str],
    ) -> None:
        response = self._send(method, path, authorized)
        if response.is_error:
            raise exception_for_response(response)

    def _run_with_retry(
        self,
        method: str,
        path: str,
        fn: Callable[[dict[str, str]], _Ret],
    ) -> _Ret:
        attempt = 0
        while True:
            authorized = _authorize(self._auth, method, path)
            try:
                return fn(authorized)
            except _RETRYABLE_EXCEPTIONS as exc:
                _pause_before_retry(method, path, attempt, exc)
            attempt += 1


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
    ) -> None:
        self._client = client
        self._auth = auth

    async def request(  # noqa: WPS211
        self,
        method: str,
        path: str,
        *,
        response_model: type[ModelT],
        json_body: Optional[object] = None,
        query_params: QueryParams = None,
    ) -> ModelT:
        """Send an async HTTP request and return the deserialized response.

        Retries automatically on transient failures for safe HTTP methods.

        Args:
            method: HTTP method (GET, POST, etc.).
            path: URL path relative to the base URL.
            response_model: Pydantic model class to deserialize into.
            json_body: JSON-serializable request body.
            query_params: Query parameters.

        Returns:
            Deserialized response as the specified Pydantic model.

        Raises:
            RetryExhaustedError: When all retries for a safe method are spent.
            SmartbrokerApiError: On any non-retryable HTTP error.
        """
        return await self._arun_with_retry(  # noqa: WPS476
            method,
            path,
            lambda authorized: self._attempt(
                method,
                path,
                response_model=response_model,
                json_body=json_body,
                query_params=query_params,
                authorized=authorized,
            ),
        )

    async def request_list(
        self,
        method: str,
        path: str,
        *,
        response_model: type[ModelT],
    ) -> list[ModelT]:
        """Send an async HTTP request and return a deserialized list of models.

        Args:
            method: HTTP method (GET, etc.).
            path: URL path relative to the base URL.
            response_model: Pydantic model class for each list item.

        Returns:
            List of deserialized Pydantic models.

        Raises:
            RetryExhaustedError: When all retries for a safe method are spent.
            SmartbrokerApiError: On any non-retryable HTTP error.
        """
        return await self._arun_with_retry(  # noqa: WPS476
            method,
            path,
            lambda authorized: self._attempt_list(
                method,
                path,
                response_model=response_model,
                authorized=authorized,
            ),
        )

    async def request_void(
        self,
        method: str,
        path: str,
    ) -> None:
        """Send an async HTTP request that expects no response body.

        Args:
            method: HTTP method (DELETE, etc.).
            path: URL path relative to the base URL.

        Raises:
            SmartbrokerApiError: On any HTTP error response.
        """
        await self._arun_with_retry(
            method,
            path,
            lambda authorized: self._attempt_void(method, path, authorized=authorized),
        )

    async def _send(
        self,
        method: str,
        path: str,
        authorized: dict[str, str],
        json_body: Optional[object] = None,
        query_params: QueryParams = None,
    ) -> httpx.Response:
        _log_request(method, path)
        with translating(method, path):
            start = time.perf_counter()
            response = await self._client.request(
                method, path, headers=authorized, json=json_body, params=query_params
            )
        elapsed_ms = round((time.perf_counter() - start) * 1000)
        _log_response(method, response, elapsed_ms)
        return response

    async def _attempt(  # noqa: WPS211
        self,
        method: str,
        path: str,
        *,
        response_model: type[ModelT],
        json_body: Optional[object],
        query_params: QueryParams,
        authorized: dict[str, str],
    ) -> ModelT:
        response = await self._send(
            method, path, authorized, json_body=json_body, query_params=query_params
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
        authorized: dict[str, str],
    ) -> list[ModelT]:
        response = await self._send(method, path, authorized)
        if response.is_error:
            raise exception_for_response(response)
        return deserialize_list(response, response_model)

    async def _attempt_void(
        self,
        method: str,
        path: str,
        *,
        authorized: dict[str, str],
    ) -> None:
        response = await self._send(method, path, authorized)
        if response.is_error:
            raise exception_for_response(response)

    async def _arun_with_retry(
        self,
        method: str,
        path: str,
        fn: Callable[[dict[str, str]], Awaitable[_Ret]],
    ) -> _Ret:
        attempt = 0
        while True:
            authorized = await _aauthorize(self._auth, method, path)  # noqa: WPS476
            try:
                return await fn(authorized)  # noqa: WPS476
            except _RETRYABLE_EXCEPTIONS as exc:
                await _apause_before_retry(method, path, attempt, exc)  # noqa: WPS476
            attempt += 1
