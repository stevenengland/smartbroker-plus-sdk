"""One read of a credential's token row, kept with the key it was read under.

A command reads the row once, before the issuer check, which binds the read
into the ``CheckedTarget``. Whether it proceeds, what it sends and which error
it reports all come from that read, even when another process replaces or
removes the row while the command runs. :func:`snapshot_token` is the only
place that builds a :class:`TokenSnapshot`; like ``CheckedTarget``, building
one takes a proof private to this module.
"""

import dataclasses
from typing import Optional

from smartbroker_plus_sdk import CachedToken, FileTokenCache
from smartbroker_plus_sdk._cli._seal import Seal

_ONLY_READ = "TokenSnapshot is built only by snapshot_token."
_SEAL = Seal(_ONLY_READ)


@dataclasses.dataclass(frozen=True)
class TokenSnapshot:
    """The token row a command read for one credential.

    Attributes:
        cache_key: The key the row was read under.
        token: The token the row held, or ``None`` when there was none.
    """

    cache_key: str
    token: Optional[CachedToken]
    proof: dataclasses.InitVar[object]

    def __post_init__(self, proof: object) -> None:
        _SEAL.check(proof)


def snapshot_token(cache: FileTokenCache, cache_key: str) -> TokenSnapshot:
    """Read the row under ``cache_key`` once.

    Args:
        cache: The token cache.
        cache_key: The credential's cache key.

    Returns:
        The snapshot of that row.
    """
    return TokenSnapshot(cache_key=cache_key, token=cache.load(cache_key), proof=_SEAL)
