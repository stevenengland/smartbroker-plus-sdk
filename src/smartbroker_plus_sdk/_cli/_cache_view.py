"""The cached credentials as one read found them, each resolved with its token row.

:meth:`CredentialCache.read <smartbroker_plus_sdk._cli._credential_cache.CredentialCache.read>`
builds a view and is the only place that does. It holds the token cache's
keys, the active pointer and the preferences rows, legacy rows already given
the aliases the migration would write, and changes nothing on disk.

A credential leaves the view only as a :class:`CredentialRead`: its entry
paired with the one read of its token row, which :meth:`CacheView.read` makes,
at most once per credential and view, when the command first resolves it.
Every query a command makes goes through it: the active credential, one
named by an alias, the configured ones, the cached ones the login picker
offers, the one configured for an environment and the ones whose aliases a
login may not take. No caller reads the preferences rows. A token row that
binds the server that issued its pair describes its credential (see
``read_credential``): its server, environment and alias win over a leftover
preferences row, and such a row makes its credential a configured one even
without a preferences row. Every query follows, and an alias two credentials
claim names the one whose row binds it. The one-credential-per-environment
rule is judged here too, on the same reads.
"""

from types import MappingProxyType
from typing import Collection, Final, Iterable, Mapping, Optional

from smartbroker_plus_sdk import FileTokenCache
from smartbroker_plus_sdk._auth._credential_prefs import CredentialPreferences
from smartbroker_plus_sdk._cli._credential import (
    AliasResolutionError,
    CredentialEntry,
    ReservedCredential,
    resolve_alias,
)
from smartbroker_plus_sdk._cli._credential_read import CredentialRead, read_credential

_RESERVED_ALIASES = frozenset(member.value for member in ReservedCredential)
_Candidate = tuple[CredentialEntry, bool]
"""A credential an alias may name, and whether its row binds it."""


class CacheView:
    """The credentials a cache directory holds, as one read found them.

    Args:
        tokens: The token cache the rows are read from, when resolved.
        cached_keys: The token cache's keys, in its order.
        active_key: The active credential's cache key, or ``None``.
        prefs: The preferences rows by cache key, legacy rows aliased.
        derived: The aliases given to legacy rows, by cache key, in the
            order they were given: what migrating this view writes back.
        claims: The named environment each raw preferences row gives, by
            cache key, rows that do not parse included.
    """

    def __init__(
        self,
        tokens: FileTokenCache,
        cached_keys: list[str],
        active_key: Optional[str],
        prefs: Mapping[str, CredentialPreferences],
        derived: Mapping[str, str],
        claims: Mapping[str, str],
    ) -> None:
        self.cached_keys: Final = tuple(cached_keys)
        """The token cache's keys, in its order."""
        self.active_key: Final = active_key
        """The active credential's cache key, or ``None``."""
        self.derived: Final[Mapping[str, str]] = MappingProxyType(dict(derived))
        """The aliases given to legacy rows, by cache key, in the order given."""
        self._tokens = tokens
        self._reads: dict[str, CredentialRead] = {}
        self._prefs = dict(prefs)
        self._claims = dict(claims)

    def read(self, cache_key: str) -> CredentialRead:
        """The credential under ``cache_key``, with the one read of its token row.

        Args:
            cache_key: The credential's cache key.

        Returns:
            Its entry and its row, the row read on the first call only.
        """
        known = self._reads.get(cache_key)
        if known is None:
            known = read_credential(
                self._tokens, cache_key, self._prefs.get(cache_key), self.active_key
            )
            self._reads[cache_key] = known
        return known

    def active(self) -> Optional[CredentialRead]:
        """The active credential, or ``None`` when none is active.

        Returns:
            Its read.
        """
        if self.active_key is None:
            return None
        return self.read(self.active_key)

    def named(self, alias: str) -> CredentialRead:
        """The credential ``alias`` names, by the rules of ``resolve_alias``.

        Every configured credential is read, in the order of the
        preferences rows and then of the token cache. For an alias a
        credential carries, those whose rows bind them are searched first,
        so an alias a row binds wins over the same alias left in another
        credential's preferences row. A reserved alias names a credential
        by its environment's API URL, not by an alias any row carries, so
        it keeps that order.

        Args:
            alias: The alias the operator typed.

        Returns:
            Its read.

        Raises:
            AliasResolutionError: If no credential carries ``alias``.
        """
        reads = _described(
            map(self.read, _alias_keys(self.cached_keys, self._prefs)), self._prefs
        )
        found = _lookup(alias, [(read.entry, read.bound) for read in reads])
        return self.read(found.cache_key)

    def would_name(self, alias: str, entry: CredentialEntry) -> bool:
        """Whether ``alias`` names ``entry`` once its row binds it.

        For a credential a login just saved: the answer ``named`` gives in a
        later command, which reads ``entry``'s new row as bound.

        Args:
            alias: The alias the operator would type.
            entry: The credential, as its new row describes it.

        Returns:
            ``True`` when no other credential comes first for ``alias``.
        """
        key = entry.cache_key
        keys = _alias_keys(self.cached_keys, self._prefs)
        if key not in keys:
            keys.append(key)
        others = _described(
            (self.read(other) for other in keys if other != key), self._prefs
        )
        candidates = {read.entry.cache_key: (read.entry, read.bound) for read in others}
        candidates[key] = (entry, True)
        ordered = [candidates[other] for other in keys if other in candidates]
        try:
            found = _lookup(alias, ordered)
        except AliasResolutionError:
            return False
        return found.cache_key == key

    def cached(self) -> list[CredentialRead]:
        """Every credential the token cache holds, in its order.

        ``auth list`` and ``auth status --all`` show these.

        Returns:
            One read per cached key.
        """
        return [self.read(key) for key in self.cached_keys]

    def offered(self) -> list[CredentialRead]:
        """The cached credentials that are configured, as the login picker offers them.

        Returns:
            One read per cached key with a preferences row or a row that
            binds its credential.
        """
        return _described(map(self.read, self.cached_keys), self._prefs)

    def configured(self, excluded: Collection[str] = ()) -> list[CredentialRead]:
        """Every configured credential but those under ``excluded`` keys.

        A credential is configured once it has a preferences row, whether or
        not it still holds a token. Scanning the token cache alone hides rows
        whose tokens were cleared or never minted, and the
        one-credential-per-environment rule counts those rows, so a guard
        that misses them lets the flow walk into a rejection it cannot
        recover from.

        Args:
            excluded: The cache keys to leave out, unread.

        Returns:
            One read per remaining cached key, then per key with only a
            preferences row.
        """
        keys = _configured_keys(self.cached_keys, self._prefs)
        return [self.read(key) for key in keys if key not in excluded]

    def in_environment(self, environment: str) -> Optional[CredentialRead]:
        """The first configured credential of a named environment, or ``None``.

        ``auth login --env`` finds the credential it logs in to this way.

        Args:
            environment: ``sand`` or ``prod``.

        Returns:
            Its read; credentials after it are not read.
        """
        reads = map(self.read, _configured_keys(self.cached_keys, self._prefs))
        return next(
            (read for read in reads if read.entry.environment == environment),
            None,
        )

    def environment_holder(
        self, environment: str, excluded: Collection[str]
    ) -> Optional[str]:
        """The credential that holds ``environment``, if one but ``excluded`` does.

        Only one credential per named environment is allowed. It is judged
        on this view: a credential's environment is its row's where the row
        binds it, else its preferences row's, and a preferences row that
        does not parse still holds the environment it names.

        Args:
            environment: ``sand`` or ``prod``.
            excluded: The cache keys a login may hold it under: its own, and
                one it is replacing.

        Returns:
            The cache key of a credential holding it, or ``None``.
        """
        claimed = [key for key in self._claims if key not in self._prefs]
        keys = [*_configured_keys(self.cached_keys, self._prefs), *claimed]
        for key in keys:
            if key in excluded:
                continue
            read = self.read(key)
            held = read.entry.environment
            if not read.bound and key not in self._prefs:
                held = self._claims.get(key)
            if held == environment:
                return key
        return None


def _described(
    reads: Iterable[CredentialRead], prefs: Collection[str]
) -> list[CredentialRead]:
    """The ``reads`` that a preferences row or a bound row describes."""
    return [read for read in reads if read.entry.cache_key in prefs or read.bound]


def _alias_keys(cached_keys: Iterable[str], prefs: Collection[str]) -> list[str]:
    """The keys aliases are looked up in: preferences rows, then cached rows."""
    cached_only = [key for key in cached_keys if key not in prefs]
    return [*prefs, *cached_only]


def _configured_keys(cached_keys: Iterable[str], prefs: Iterable[str]) -> list[str]:
    """Every key that may name a configured credential, cached ones first."""
    listed = list(cached_keys)
    prefs_only = [key for key in prefs if key not in listed]
    return [*listed, *prefs_only]


def _lookup(alias: str, candidates: list[_Candidate]) -> CredentialEntry:
    """Resolve ``alias`` among ``candidates``, those a row binds first unless reserved."""
    if alias not in _RESERVED_ALIASES:
        bound = [candidate for candidate in candidates if candidate[1]]
        unbound = [candidate for candidate in candidates if not candidate[1]]
        candidates = [*bound, *unbound]
    return resolve_alias(alias, (candidate[0] for candidate in candidates))
