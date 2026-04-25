"""Abstract base class for token cache backends."""

from abc import ABC, abstractmethod
from typing import Optional

from smartbroker_plus_sdk._auth._token_cache._cached_token import (
    CachedToken,
)


class TokenCache(ABC):
    """Strategy interface for persisting OAuth tokens."""

    @abstractmethod
    def load(self, key: str) -> Optional[CachedToken]:
        """Load a cached token by key.

        Args:
            key: Logical cache key (e.g. a client-id or profile name).

        Returns:
            The cached token, or ``None`` if not found.
        """

    @abstractmethod
    def save(self, key: str, token: CachedToken) -> None:
        """Persist a token under the given key.

        Args:
            key: Logical cache key.
            token: Token snapshot to store.
        """

    @abstractmethod
    def delete(self, key: str) -> None:
        """Remove a cached token.

        Args:
            key: Logical cache key. Missing keys are silently ignored.
        """

    @abstractmethod
    def keys(self) -> list[str]:
        """Return all keys currently stored in the cache.

        Returns:
            A list of key strings (possibly empty).
        """
