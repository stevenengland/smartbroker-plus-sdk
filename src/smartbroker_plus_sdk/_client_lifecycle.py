# GENERATED FROM _client_lifecycle_async.py — DO NOT EDIT.
# Run `python tools/unasync.py` to regenerate after editing the source.
"""Lifecycle mixin for the entry-point clients.

Source of truth for the client lifecycle mixin and its generated sync twin
in ``_client_lifecycle.py``. Edit here, then run ``python tools/unasync.py``
to regenerate the twin.
"""

from __future__ import annotations

from types import TracebackType
from typing import Self

import httpx


class _SyncClientLifecycleMixin:
    """Closes the HTTP client the entry point built, and only that one."""

    _httpx: httpx.Client
    _owns_client: bool
    _closed: bool

    def close(self) -> None:
        """Close the HTTP client this instance built.

        An injected ``httpx_client`` is left to its owner. A second call does
        nothing. Token state is kept; ``logout`` is what clears it.
        """
        if self._owns_client and not self._closed:
            self._closed = True
            self._httpx.close()

    def __enter__(self) -> Self:
        """Return the client itself for use as a context manager."""
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        """Close the client on leaving the block, without suppressing."""
        self.close()


# Flavor-neutral alias that the entry-point client imports as its base,
# keeping _client.py off a module-private name across the module boundary.
ClientLifecycleMixin = _SyncClientLifecycleMixin
