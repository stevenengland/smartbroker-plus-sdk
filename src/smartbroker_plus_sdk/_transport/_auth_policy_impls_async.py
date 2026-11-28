"""Concrete authentication policy implementations for HTTP transport."""

from collections.abc import MutableMapping

from smartbroker_plus_sdk._transport._bearer_token_source import (
    AsyncBearerTokenSource,
)

_AUTH_HEADER = "Authorization"


class AsyncBearerOnlyPolicy:
    """Adds the Authorization (Bearer) header, the only credential the API takes."""

    def __init__(self, bearer_source: AsyncBearerTokenSource) -> None:
        self._bearer_source = bearer_source

    async def apply(self, headers: MutableMapping[str, str]) -> None:
        """Inject Authorization header only.

        Args:
            headers: Mutable header mapping to inject credentials into.
        """
        token = await self._bearer_source()
        headers[_AUTH_HEADER] = f"Bearer {token}"
