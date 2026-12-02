"""A cached credential as a command resolved it, with the one read of its token row.

:func:`read_credential` is the only place that builds a
:class:`CredentialRead`, and ``CacheView`` is the only place that calls it, so
an entry and a token row are paired once, under the entry's own key. Like
``CheckedTarget``, building one takes a proof private to this module. The
issuer check takes the read whole, so what a command checks and acts on is
the row it resolved the credential with, never a second read.
"""

import dataclasses

from smartbroker_plus_sdk import FileTokenCache
from smartbroker_plus_sdk._cli._credential import CredentialEntry
from smartbroker_plus_sdk._cli._seal import Seal
from smartbroker_plus_sdk._cli._token_snapshot import TokenSnapshot, snapshot_token

_ONLY_READ = "CredentialRead is built only by read_credential."
_SEAL = Seal(_ONLY_READ)


@dataclasses.dataclass(frozen=True)
class CredentialRead:
    """A credential a command resolved, paired with its token row as read then.

    Attributes:
        entry: The credential.
        snapshot: The one read of its token row, under the entry's key.
    """

    entry: CredentialEntry
    snapshot: TokenSnapshot
    proof: dataclasses.InitVar[object]

    def __post_init__(self, proof: object) -> None:
        _SEAL.check(proof)


def read_credential(tokens: FileTokenCache, entry: CredentialEntry) -> CredentialRead:
    """Read ``entry``'s token row once and pair the two.

    Args:
        tokens: The token cache.
        entry: The credential.

    Returns:
        The credential with the read of its own row.
    """
    snapshot = snapshot_token(tokens, entry.cache_key)
    return CredentialRead(entry=entry, snapshot=snapshot, proof=_SEAL)
