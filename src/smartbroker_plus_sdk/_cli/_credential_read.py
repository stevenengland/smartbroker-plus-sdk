"""A cached credential as a command resolved it, with the one read of its token row.

:func:`read_credential` is the only place that builds a
:class:`CredentialRead`, and ``CacheView`` is the only place that calls it, so
an entry and a token row are paired once, under the entry's own key. Like
``CheckedTarget``, building one takes a proof private to this module. The
issuer check takes the read whole, so what a command checks and acts on is
the row it resolved the credential with, never a second read.

The entry is built here, from that read: a row that binds the server that
issued its pair also carries the environment and alias the login chose, in
the same record, so where it and the preferences row disagree the
preferences row is left over from an earlier login, and the row's values
win. A row that binds no server, such as one an earlier release cached, or
no row at all, is described by its preferences row as before.
"""

import dataclasses
from typing import Optional

from smartbroker_plus_sdk import FileTokenCache
from smartbroker_plus_sdk._auth._credential_prefs import CredentialPreferences
from smartbroker_plus_sdk._cli._credential import (
    CredentialEntry,
    bound_server,
    entry_for,
    issuer_preferences,
)
from smartbroker_plus_sdk._cli._environments import AuthEndpoints
from smartbroker_plus_sdk._cli._seal import Seal
from smartbroker_plus_sdk._cli._token_snapshot import TokenSnapshot, snapshot_token

_ONLY_READ = "CredentialRead is built only by read_credential."
_SEAL = Seal(_ONLY_READ)


@dataclasses.dataclass(frozen=True)
class CredentialRead:
    """A credential a command resolved, paired with its token row as read then.

    Attributes:
        entry: The credential, described by its row where the row binds it.
        snapshot: The one read of its token row, under the entry's key.
        issuer: The server that row binds, the one that issued its pair, or
            ``None`` when there is no row or it binds none. It is resolved
            here, from the same binding the entry is described by, and
            nowhere else.
    """

    entry: CredentialEntry
    snapshot: TokenSnapshot
    issuer: Optional[AuthEndpoints]
    proof: dataclasses.InitVar[object]

    def __post_init__(self, proof: object) -> None:
        _SEAL.check(proof)

    @property
    def bound(self) -> bool:
        """Whether the row binds the server that issued its pair.

        The entry's server, environment and alias are then the row's own.
        """
        return self.issuer is not None


def read_credential(
    tokens: FileTokenCache,
    cache_key: str,
    stored: Optional[CredentialPreferences],
    active_key: Optional[str],
) -> CredentialRead:
    """Read the row under ``cache_key`` once and describe the credential by it.

    Args:
        tokens: The token cache.
        cache_key: The credential's cache key.
        stored: Its preferences row, legacy rows aliased, or ``None``.
        active_key: The active credential's cache key, if any.

    Returns:
        The credential with the read of its own row.
    """
    snapshot = snapshot_token(tokens, cache_key)
    token = snapshot.token
    bound = None if token is None else issuer_preferences(token)
    issuer = None if token is None else bound_server(token)
    entry = entry_for(cache_key, _described(bound, stored), active_key)
    return CredentialRead(entry=entry, snapshot=snapshot, issuer=issuer, proof=_SEAL)


def _described(
    bound: Optional[CredentialPreferences], stored: Optional[CredentialPreferences]
) -> Optional[CredentialPreferences]:
    """The row's binding where it has one, else the preferences row.

    A bound row without an alias keeps the alias its preferences row gives.
    """
    if bound is None:
        return stored
    if bound.alias is None and stored is not None:
        return dataclasses.replace(bound, alias=stored.alias)
    return bound
