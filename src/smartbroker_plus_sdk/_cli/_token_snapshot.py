"""One read of a credential's token row, kept with the key it was read under.

A command reads the row once, before the issuer check, which binds the read
into the ``CheckedTarget``. Whether it proceeds, what it sends and which error
it reports all come from that read, even when another process replaces or
removes the row while the command runs. :func:`snapshot_token` is the only
place that builds a :class:`TokenSnapshot`; like ``CheckedTarget``, building
one takes a proof private to this module.

A row is in one of three states, held as one value: a token, a row that is
there but does not parse, or no row. The token cache tells them apart from
one read of its file (``FileTokenCache.read_row``), so a row another process
removes meanwhile reads as missing, never as unparsable. ``auth logout``
removes an unparsable row, while nothing can be sent with it.
"""

import dataclasses
from typing import Optional, Union

from smartbroker_plus_sdk import CachedToken, FileTokenCache, UnparsableRow
from smartbroker_plus_sdk._cli._seal import Seal

_ONLY_READ = "TokenSnapshot is built only by snapshot_token."
_SEAL = Seal(_ONLY_READ)

Row = Union[CachedToken, UnparsableRow, None]


@dataclasses.dataclass(frozen=True)
class TokenSnapshot:
    """The token row a command read for one credential.

    Attributes:
        cache_key: The key the row was read under.
        row: The token the row held, ``UnparsableRow.ROW`` when it held
            something else, or ``None`` when there was no row.
    """

    cache_key: str
    row: Row
    proof: dataclasses.InitVar[object]

    def __post_init__(self, proof: object) -> None:
        _SEAL.check(proof)

    @property
    def token(self) -> Optional[CachedToken]:
        """The token the row held, or ``None`` when there was none to send."""
        return self.row if isinstance(self.row, CachedToken) else None

    @property
    def has_row(self) -> bool:
        """Whether a row was there, parsed or not."""
        return self.row is not None


def snapshot_token(cache: FileTokenCache, cache_key: str) -> TokenSnapshot:
    """Read the row under ``cache_key`` once.

    Args:
        cache: The token cache.
        cache_key: The credential's cache key.

    Returns:
        The snapshot of that row.
    """
    return TokenSnapshot(
        cache_key=cache_key, row=cache.read_row(cache_key), proof=_SEAL
    )
