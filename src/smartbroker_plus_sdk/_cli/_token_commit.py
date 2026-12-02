"""Which cached row a command may write the token it obtained over."""

import dataclasses
from typing import Optional

from smartbroker_plus_sdk import CachedToken, FileTokenCache
from smartbroker_plus_sdk._auth._token_cache._replace_outcome import (
    ReplaceOutcome,
)


@dataclasses.dataclass(frozen=True)
class TokenCommit:
    """How a command writes a token, given the row it started from.

    The rule, decided once per command:

    * No row when the command started: the token creates it.
    * A row, and the command binds a secret it was given or prompted for:
      the token replaces whatever row is there by then, but never recreates
      one a logout removed meanwhile.
    * A row, and the command reuses the cached secret: the token replaces
      only the row it started from, so it never undoes a newer one another
      command saved meanwhile, such as a finished rotation.

    Attributes:
        started_from: The row the command loaded before its request, or
            ``None`` when there was none.
        binds_secret: Whether the command binds the secret it was given or
            prompted for, rather than reusing the cached one.
    """

    started_from: Optional[CachedToken]
    binds_secret: bool

    def write(
        self, cache: FileTokenCache, key: str, token: CachedToken
    ) -> ReplaceOutcome:
        """Write ``token`` under ``key`` as the rule allows.

        Args:
            cache: The token cache.
            key: The credential's cache key.
            token: The token the command obtained.

        Returns:
            Whether ``token`` was saved, and if not, whether the row had
            changed or was gone.
        """
        if self.started_from is None:
            cache.save(key, token)
            return ReplaceOutcome.SAVED
        expected = None if self.binds_secret else self.started_from.access_token
        return cache._replace_if(key, token, expected_access_token=expected)
