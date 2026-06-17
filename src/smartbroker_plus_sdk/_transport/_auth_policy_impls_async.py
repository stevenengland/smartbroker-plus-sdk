"""Concrete authentication policy implementations for HTTP transport."""

import inspect
from collections.abc import MutableMapping
from typing import Callable, Union

BearerTokenSource = Union[str, Callable[[], object]]

_AUTH_HEADER = "Authorization"


async def _resolve_token(source: BearerTokenSource) -> object:
    """Resolve a bearer token from a string or callable, awaiting if needed.

    Args:
        source: A raw token string or a callable returning a token (which
            may itself be awaitable).

    Returns:
        The resolved token, ready to render into the Authorization header.
    """
    if callable(source):
        called = source()
        if inspect.isawaitable(called):
            return await called
        return called
    return source


class AsyncApiKeyBearerPolicy:
    """Adds Authorization (Bearer) and optionally X-API-KEY headers.

    Used for the main B2B API. When ``api_key`` is ``None`` the
    ``X-API-KEY`` header is omitted; when it is a string the header is
    injected as normal.
    """

    def __init__(self, api_key: str | None, bearer_source: BearerTokenSource) -> None:
        self._api_key = api_key
        self._bearer_source = bearer_source

    async def apply(self, headers: MutableMapping[str, str]) -> None:
        """Inject Authorization and (when api_key is set) X-API-KEY headers.

        Skips setting Authorization if it is already present so that a
        caller (e.g. the 2FA-guarded transport) can pre-resolve and inject
        the bearer token once and guarantee the same token is used for both
        the 2FA step and the actual request.

        Args:
            headers: Mutable header mapping to inject credentials into.
        """
        if _AUTH_HEADER not in headers:
            token = await _resolve_token(self._bearer_source)
            headers[_AUTH_HEADER] = f"Bearer {token}"
        if self._api_key is not None:
            headers["X-API-KEY"] = self._api_key


class AsyncBearerOnlyPolicy:
    """Adds Authorization (Bearer) header only.

    Used for auxiliary services that do not accept the X-API-KEY header.
    """

    def __init__(self, bearer_source: BearerTokenSource) -> None:
        self._bearer_source = bearer_source

    async def apply(self, headers: MutableMapping[str, str]) -> None:
        """Inject Authorization header only.

        Args:
            headers: Mutable header mapping to inject credentials into.
        """
        token = await _resolve_token(self._bearer_source)
        headers[_AUTH_HEADER] = f"Bearer {token}"


class AsyncNoAuthPolicy:
    """No-op auth policy for unauthenticated endpoints."""

    async def apply(self, headers: MutableMapping[str, str]) -> None:
        """Apply no authentication headers.

        Args:
            headers: Mutable header mapping (unchanged).
        """
