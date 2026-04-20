"""No-op token cache that never persists anything."""

from typing import Optional

from smartbroker_plus_api._auth._token_cache._cached_token import (
    CachedToken,
)
from smartbroker_plus_api._auth._token_cache._token_cache import TokenCache


_EMPTY: tuple[str, ...] = ()


class NullTokenCache(TokenCache):
    """Token cache that silently discards all writes."""

    def load(self, key: str) -> Optional[CachedToken]:
        """Always returns ``None``.

        Args:
            key: Ignored.

        Returns:
            Always ``None``.
        """
        loaded: Optional[CachedToken] = None
        return loaded

    def save(self, key: str, token: CachedToken) -> None:
        """No-op.

        Args:
            key: Ignored.
            token: Ignored.
        """

    def delete(self, key: str) -> None:
        """No-op.

        Args:
            key: Ignored.
        """

    def keys(self) -> list[str]:
        """Always returns an empty list.

        Returns:
            Empty list.
        """
        return list(_EMPTY)
