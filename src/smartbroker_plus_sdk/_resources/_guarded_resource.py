"""Shared scaffolding for resources whose mutating endpoints require 2FA.

Every guarded resource (Orders, OrderModifications, ...) needs the same
three pieces of state — a ``TwoFactorGuardedHttpTransport``, an optional
``bearer_is_stale`` predicate, and an optional ``bearer_refresher`` —
plus the same wrapper that runs each guarded request through the
2FA-aware cascade. These mixins centralise both pieces so individual
resources only carry the parts that vary.
"""

from collections.abc import Awaitable
from typing import Callable, Optional, TypeVar

from smartbroker_plus_sdk._error_mapping import (
    async_cascade_two_factor_request,
    cascade_two_factor_request,
)
from smartbroker_plus_sdk._transport._two_factor_guard import (
    AsyncTwoFactorGuardedHttpTransport,
    TwoFactorGuardedHttpTransport,
)

_GuardedResult = TypeVar("_GuardedResult")

# Bearer-refresh callbacks, one per flavor. Guarded resources import the
# async alias and let ``tools/unasync.py`` rewrite it to the sync one in the
# generated twin, keeping both annotations shallow enough for the linter.
Refresher = Callable[[], object]
AsyncRefresher = Callable[[], Awaitable[object]]


class GuardedResourceMixin:
    """Sync mixin storing guard wiring and routing calls through the cascade."""

    def __init__(
        self,
        http_guard: TwoFactorGuardedHttpTransport,
        bearer_is_stale: Optional[Callable[[], bool]] = None,
        bearer_refresher: Optional[Refresher] = None,
    ) -> None:
        self._http_guard = http_guard
        self._bearer_is_stale = bearer_is_stale
        self._bearer_refresher = bearer_refresher

    def _guarded(self, attempt: Callable[[], _GuardedResult]) -> _GuardedResult:
        if self._bearer_is_stale is not None and self._bearer_refresher is not None:
            return cascade_two_factor_request(
                attempt, self._bearer_is_stale, self._bearer_refresher
            )
        return attempt()


class AsyncGuardedResourceMixin:
    """Async mixin storing guard wiring and routing calls through the async cascade."""

    def __init__(
        self,
        http_guard: AsyncTwoFactorGuardedHttpTransport,
        bearer_is_stale: Optional[Callable[[], bool]] = None,
        bearer_refresher: Optional[AsyncRefresher] = None,
    ) -> None:
        self._http_guard = http_guard
        self._bearer_is_stale = bearer_is_stale
        self._bearer_refresher = bearer_refresher

    async def _guarded(
        self, attempt: Callable[[], Awaitable[_GuardedResult]]
    ) -> _GuardedResult:
        if self._bearer_is_stale is not None and self._bearer_refresher is not None:
            return await async_cascade_two_factor_request(
                attempt, self._bearer_is_stale, self._bearer_refresher
            )
        return await attempt()
