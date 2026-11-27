"""Lifecycle mixin for the entry-point clients.

Source of truth for the client lifecycle mixin and its generated sync twin
in ``_client_lifecycle.py``. Edit here, then run ``python tools/unasync.py``
to regenerate the twin.
"""

from __future__ import annotations

from types import TracebackType
from typing import Self

import httpx


class _AsyncClientLifecycleMixin:
    """Closes the HTTP client the entry point built, and only that one."""

    _httpx: httpx.AsyncClient
    _owns_client: bool
    _closed: bool

    async def aclose(self) -> None:
        """Close the HTTP client this instance built.

        An injected ``httpx_client`` is left to its owner. A second call does
        nothing. Token state is kept; ``logout`` is what clears it.
        """
        if self._owns_client and not self._closed:
            self._closed = True
            await self._httpx.aclose()

    async def __aenter__(self) -> Self:
        """Return the client itself for use as a context manager."""
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Close the client on leaving the block, without suppressing."""
        await self.aclose()


# Flavor-neutral alias that the entry-point client imports as its base,
# keeping _client.py off a module-private name across the module boundary.
ClientLifecycleMixin = _AsyncClientLifecycleMixin
