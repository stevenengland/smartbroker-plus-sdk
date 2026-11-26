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


async def _apply_bearer(
    headers: MutableMapping[str, str],
    source: BearerTokenSource,
) -> None:
    """Set the Authorization header from the token source.

    Args:
        headers: Mutable header mapping to inject the bearer into.
        source: A raw token string or a callable returning a token.
    """
    token = await _resolve_token(source)
    headers[_AUTH_HEADER] = f"Bearer {token}"


class AsyncBearerOnlyPolicy:
    """Adds the Authorization (Bearer) header, the only credential the API takes."""

    def __init__(self, bearer_source: BearerTokenSource) -> None:
        self._bearer_source = bearer_source

    async def apply(self, headers: MutableMapping[str, str]) -> None:
        """Inject Authorization header only.

        Args:
            headers: Mutable header mapping to inject credentials into.
        """
        await _apply_bearer(headers, self._bearer_source)
