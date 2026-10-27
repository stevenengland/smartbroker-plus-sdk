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
from smartbroker_plus_sdk._transport._response import (
    ModelT,
    QueryParams,
    deserialize,
    deserialize_list,
)
from smartbroker_plus_sdk._transport._retry import RetryPolicy
from smartbroker_plus_sdk._transport._translation import translating

logger = logging.getLogger(__name__)

_LOG_REQUEST = "HTTP %s %s"
_LOG_RESPONSE = "HTTP %s %s -> %d (%d ms)"
_LOG_RETRY = "retry %d/%d after %d ms (%s)"
_LOG_RETRY_EXHAUSTED = "retry exhausted for %s %s after %d attempts"

_RETRYABLE_EXCEPTIONS = (ServerError, NetworkError)
_SAFE_METHODS = frozenset(("GET", "HEAD", "OPTIONS"))
_Ret = TypeVar("_Ret")


def _backoff_delay(policy: RetryPolicy, attempt: int) -> float:
    """Calculate the exponential backoff delay for the given attempt number."""
    return min(policy.base_delay * (2**attempt), policy.max_delay)


def _should_retry(exc: Exception) -> bool:
    """Whether a caught retryable-class exception is worth replaying.

    Args:
        exc: The exception the retry wrapper caught.

    Returns:
        False only for a transport failure classified as deterministic.
    """
    return exc.retryable if isinstance(exc, NetworkError) else True


def _log_retry(policy: RetryPolicy, attempt: int, delay: float, exc: Exception) -> None:
    """Announce the pause before the next attempt."""
    logger.warning(
        _LOG_RETRY,
        attempt + 1,
        policy.max_retries,
        round(delay * 1000),
        type(exc).__name__,
    )


def _exhausted(
    policy: RetryPolicy, method: str, path: str, final: SmartbrokerApiError
) -> RetryExhaustedError:
    """Report the spent retry budget and build the error that says so.

    Args:
        policy: The retry policy in force.
        method: HTTP method of the request.
        path: URL path of the request.
        final: The failure the final attempt raised.

    Returns:
        The exhaustion error carrying ``final`` as its ``last_error``.
    """
    logger.warning(_LOG_RETRY_EXHAUSTED, method, path, policy.max_retries + 1)
    return RetryExhaustedError(
        f"All {policy.max_retries} retries exhausted", last_error=final
    )


def _pause_before_retry(policy: RetryPolicy, attempt: int, exc: Exception) -> None:
    """Back off before the next attempt, or give up on this failure.

    Args:
        policy: The retry policy in force.
        attempt: Zero-based index of the attempt that just failed.
        exc: The failure that attempt raised.

    Raises:
        Exception: ``exc`` itself, when replaying it cannot help.
    """
    if not _should_retry(exc):
        raise exc
    delay = _backoff_delay(policy, attempt)
    _log_retry(policy, attempt, delay, exc)
    time.sleep(delay)


async def _apause_before_retry(
    policy: RetryPolicy, attempt: int, exc: Exception
) -> None:
    """Await the backoff before the next attempt, or give up on this failure.

    Args:
        policy: The retry policy in force.
        attempt: Zero-based index of the attempt that just failed.
        exc: The failure that attempt raised.

    Raises:
        Exception: ``exc`` itself, when replaying it cannot help.
    """
    if not _should_retry(exc):
        raise exc
    delay = _backoff_delay(policy, attempt)
    _log_retry(policy, attempt, delay, exc)
    await asyncio.sleep(delay)


def _authorize(
    auth: AuthPolicy,
    method: str,
    path: str,
    extra_headers: Optional[dict[str, str]],
) -> dict[str, str]:
    """Resolve the headers one attempt sends, auth applied.

    Args:
        auth: The auth policy to apply.
        method: HTTP method of the request.
        path: URL path of the request.
        extra_headers: Caller headers the policy adds to.

    Returns:
        A fresh header dict; the policy mutates it in place.
    """
    built: dict[str, str] = dict(extra_headers or {})
    with translating(method, path):
        auth.apply(built)
    return built


async def _aauthorize(
    auth: AsyncAuthPolicy,
    method: str,
    path: str,
    extra_headers: Optional[dict[str, str]],
) -> dict[str, str]:
    """Await the headers one attempt sends, auth applied.

    Args:
        auth: The auth policy to apply.
        method: HTTP method of the request.
        path: URL path of the request.
        extra_headers: Caller headers the policy adds to.

    Returns:
        A fresh header dict; the policy mutates it in place.
    """
    built: dict[str, str] = dict(extra_headers or {})
    with translating(method, path):
        await auth.apply(built)
    return built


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
                authorized=_authorize(self._auth, method, path, headers),
            )
        return self._run_with_retry(
            method,
            path,
            headers,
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
                authorized=_authorize(self._auth, method, path, headers),
            )
        return self._run_with_retry(
            method,
            path,
            headers,
            lambda authorized: self._attempt_list(
                method,
                path,
                response_model=response_model,
                query_params=query_params,
                authorized=authorized,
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
            self._attempt_void(
                method, path, authorized=_authorize(self._auth, method, path, headers)
            )
            return
        self._run_with_retry(
            method,
            path,
            headers,
            lambda authorized: self._attempt_void(method, path, authorized=authorized),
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

        A response the caller's own client refuses is the one exception
        to that: a client configured to raise for an error status — a
        response hook calling ``raise_for_status`` — leaves no response
        to hand back, so the failure is raised, mapped by status like
        any other error response.

        Args:
            method: HTTP method (GET, POST, etc.).
            path: URL path relative to the base URL.
            headers: Extra headers merged before auth policy is applied.
            json_body: Optional JSON-serializable request body.

        Returns:
            The raw ``httpx.Response``.

        Raises:
            SmartbrokerApiError: On a transport failure, or when the
                caller's client raised for the response status.
        """
        return self._send(
            method,
            path,
            _authorize(self._auth, method, path, headers),
            json_body=json_body,
        )

    def _send(
        self,
        method: str,
        path: str,
        authorized: dict[str, str],
        json_body: Optional[object] = None,
        query_params: QueryParams = None,
    ) -> httpx.Response:
        logger.debug(_LOG_REQUEST, method, path)
        with translating(method, path):
            start = time.perf_counter()
            response = self._client.request(
                method, path, headers=authorized, json=json_body, params=query_params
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
        query_params: QueryParams,
        authorized: dict[str, str],
    ) -> list[ModelT]:
        response = self._send(method, path, authorized, query_params=query_params)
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
        headers: Optional[dict[str, str]],
        fn: Callable[[dict[str, str]], _Ret],
    ) -> _Ret:
        for attempt in range(self._retry_policy.max_retries):
            authorized = _authorize(self._auth, method, path, headers)
            try:
                return fn(authorized)
            except _RETRYABLE_EXCEPTIONS as exc:
                _pause_before_retry(self._retry_policy, attempt, exc)
        authorized = _authorize(self._auth, method, path, headers)
        try:
            return fn(authorized)
        except _RETRYABLE_EXCEPTIONS as final:
            if not _should_retry(final):
                raise
            raise _exhausted(self._retry_policy, method, path, final) from final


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
                authorized=await _aauthorize(self._auth, method, path, headers),
            )
        return await self._arun_with_retry(  # noqa: WPS476
            method,
            path,
            headers,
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
                authorized=await _aauthorize(self._auth, method, path, headers),
            )
        return await self._arun_with_retry(  # noqa: WPS476
            method,
            path,
            headers,
            lambda authorized: self._attempt_list(
                method,
                path,
                response_model=response_model,
                query_params=query_params,
                authorized=authorized,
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
            await self._attempt_void(
                method,
                path,
                authorized=await _aauthorize(self._auth, method, path, headers),
            )
            return
        await self._arun_with_retry(
            method,
            path,
            headers,
            lambda authorized: self._attempt_void(method, path, authorized=authorized),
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

        A response the caller's own client refuses is the one exception
        to that: a client configured to raise for an error status — a
        response hook calling ``raise_for_status`` — leaves no response
        to hand back, so the failure is raised, mapped by status like
        any other error response.

        Args:
            method: HTTP method (GET, POST, etc.).
            path: URL path relative to the base URL.
            headers: Extra headers merged before auth policy is applied.
            json_body: Optional JSON-serializable request body.

        Returns:
            The raw ``httpx.Response``.

        Raises:
            SmartbrokerApiError: On a transport failure, or when the
                caller's client raised for the response status.
        """
        return await self._send(
            method,
            path,
            await _aauthorize(self._auth, method, path, headers),
            json_body=json_body,
        )

    async def _send(
        self,
        method: str,
        path: str,
        authorized: dict[str, str],
        json_body: Optional[object] = None,
        query_params: QueryParams = None,
    ) -> httpx.Response:
        logger.debug(_LOG_REQUEST, method, path)
        with translating(method, path):
            start = time.perf_counter()
            response = await self._client.request(
                method, path, headers=authorized, json=json_body, params=query_params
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
        query_params: QueryParams,
        authorized: dict[str, str],
    ) -> list[ModelT]:
        response = await self._send(method, path, authorized, query_params=query_params)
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
        headers: Optional[dict[str, str]],
        fn: Callable[[dict[str, str]], Awaitable[_Ret]],
    ) -> _Ret:
        for attempt in range(self._retry_policy.max_retries):
            authorized = await _aauthorize(  # noqa: WPS476
                self._auth, method, path, headers
            )
            try:
                return await fn(authorized)  # noqa: WPS476
            except _RETRYABLE_EXCEPTIONS as exc:
                await _apause_before_retry(  # noqa: WPS476
                    self._retry_policy, attempt, exc
                )
        authorized = await _aauthorize(self._auth, method, path, headers)
        try:
            return await fn(authorized)
        except _RETRYABLE_EXCEPTIONS as final:
            if not _should_retry(final):
                raise
            raise _exhausted(self._retry_policy, method, path, final) from final
