"""Authentication policy protocols and implementations for HTTP transport."""

import inspect
from collections.abc import Awaitable, MutableMapping
from typing import Callable, Protocol, Union

BearerTokenSource = Union[str, Callable[[], str]]

_AUTH_HEADER = "Authorization"

_AsyncTokenResult = Union[str, Awaitable[str]]
AsyncBearerTokenSource = Union[str, Callable[[], _AsyncTokenResult]]


def _resolve_token(source: BearerTokenSource) -> str:
    """Resolve a bearer token from a static string or callable.

    Args:
        source: Either a raw token string or a callable returning one.

    Returns:
        The resolved token string.
    """
    if callable(source):
        return source()
    return source


async def _resolve_token_async(source: AsyncBearerTokenSource) -> str:
    """Resolve a bearer token, awaiting the result if it is a coroutine.

    Args:
        source: A raw token string, a sync callable, or an async callable.

    Returns:
        The resolved token string.
    """
    if callable(source):
        called = source()
        if inspect.isawaitable(called):
            return await called
        return called
    return source


class AuthPolicy(Protocol):
    """Augments outbound request headers with authentication credentials."""

    def apply(self, headers: MutableMapping[str, str]) -> None:
        """Inject auth headers into the given mapping.

        Args:
            headers: Mutable header mapping to inject credentials into.
        """


class AsyncAuthPolicy(Protocol):
    """Async variant of AuthPolicy for coroutine-based token sources."""

    async def apply(self, headers: MutableMapping[str, str]) -> None:
        """Inject auth headers asynchronously into the given mapping.

        Args:
            headers: Mutable header mapping to inject credentials into.
        """


class ApiKeyBearerPolicy:
    """Adds Authorization (Bearer) and optionally X-API-KEY headers.

    Used for the main B2B API. When ``api_key`` is ``None`` the
    ``X-API-KEY`` header is omitted; when it is a string the header is
    injected as normal.
    """

    def __init__(self, api_key: str | None, bearer_source: BearerTokenSource) -> None:
        self._api_key = api_key
        self._bearer_source = bearer_source

    def apply(self, headers: MutableMapping[str, str]) -> None:
        """Inject Authorization and (when api_key is set) X-API-KEY headers.

        Skips setting Authorization if it is already present so that a
        caller (e.g. TwoFactorGuardedHttpTransport) can pre-resolve and
        inject the bearer token once and guarantee the same token is used
        for both the 2FA step and the actual request.

        Args:
            headers: Mutable header mapping to inject credentials into.
        """
        if _AUTH_HEADER not in headers:
            token = _resolve_token(self._bearer_source)
            headers[_AUTH_HEADER] = f"Bearer {token}"
        if self._api_key is not None:
            headers["X-API-KEY"] = self._api_key


class BearerOnlyPolicy:
    """Adds Authorization (Bearer) header only.

    Used for auxiliary services that do not accept the X-API-KEY header.
    """

    def __init__(self, bearer_source: BearerTokenSource) -> None:
        self._bearer_source = bearer_source

    def apply(self, headers: MutableMapping[str, str]) -> None:
        """Inject Authorization header only.

        Args:
            headers: Mutable header mapping to inject credentials into.
        """
        token = _resolve_token(self._bearer_source)
        headers[_AUTH_HEADER] = f"Bearer {token}"


class AsyncApiKeyBearerPolicy:
    """Async variant of ApiKeyBearerPolicy.

    When ``api_key`` is ``None`` the ``X-API-KEY`` header is omitted.
    """

    def __init__(
        self, api_key: str | None, bearer_source: AsyncBearerTokenSource
    ) -> None:
        self._api_key = api_key
        self._bearer_source = bearer_source

    async def apply(self, headers: MutableMapping[str, str]) -> None:
        """Inject Authorization and (when api_key is set) X-API-KEY headers asynchronously.

        Skips setting Authorization if it is already present so that a
        caller (e.g. AsyncTwoFactorGuardedHttpTransport) can pre-resolve
        and inject the bearer token once and guarantee the same token is
        used for both the 2FA step and the actual request.

        Args:
            headers: Mutable header mapping to inject credentials into.
        """
        if _AUTH_HEADER not in headers:
            token = await _resolve_token_async(self._bearer_source)
            headers[_AUTH_HEADER] = f"Bearer {token}"
        if self._api_key is not None:
            headers["X-API-KEY"] = self._api_key


class AsyncBearerOnlyPolicy:
    """Async variant of BearerOnlyPolicy."""

    def __init__(self, bearer_source: AsyncBearerTokenSource) -> None:
        self._bearer_source = bearer_source

    async def apply(self, headers: MutableMapping[str, str]) -> None:
        """Inject Authorization header only, asynchronously.

        Args:
            headers: Mutable header mapping to inject credentials into.
        """
        token = await _resolve_token_async(self._bearer_source)
        headers[_AUTH_HEADER] = f"Bearer {token}"


class NoAuthPolicy:
    """No-op auth policy for unauthenticated endpoints."""

    def apply(self, headers: MutableMapping[str, str]) -> None:
        """Apply no authentication headers.

        Args:
            headers: Mutable header mapping (unchanged).
        """


class AsyncNoAuthPolicy:
    """Async no-op auth policy for unauthenticated endpoints."""

    async def apply(self, headers: MutableMapping[str, str]) -> None:
        """Apply no authentication headers asynchronously.

        Args:
            headers: Mutable header mapping (unchanged).
        """
