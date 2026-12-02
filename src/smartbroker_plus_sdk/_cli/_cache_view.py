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
login may not take. No caller reads the preferences rows, so a rule that lets
the token row decide an entry (an alias or environment bound to the row)
changes :meth:`CacheView.read` and what it pairs, and every query follows.
"""

from typing import Collection, Iterator, Mapping, Optional

from smartbroker_plus_sdk import FileTokenCache
from smartbroker_plus_sdk._auth._credential_prefs import CredentialPreferences
from smartbroker_plus_sdk._cli._credential import entry_for, resolve_alias
from smartbroker_plus_sdk._cli._credential_read import CredentialRead, read_credential


class CacheView:
    """The credentials a cache directory holds, as one read found them.

    Args:
        tokens: The token cache the rows are read from, when resolved.
        cached_keys: The token cache's keys, in its order.
        active_key: The active credential's cache key, or ``None``.
        prefs: The preferences rows by cache key, legacy rows aliased.
        derived: The aliases given to legacy rows, by cache key, in the
            order they were given: what migrating this view writes back.
    """

    def __init__(
        self,
        tokens: FileTokenCache,
        cached_keys: list[str],
        active_key: Optional[str],
        prefs: Mapping[str, CredentialPreferences],
        derived: Mapping[str, str],
    ) -> None:
        self._tokens = tokens
        self._reads: dict[str, CredentialRead] = {}
        self._cached_keys = tuple(cached_keys)
        self._active_key = active_key
        self._prefs = dict(prefs)
        self._derived = dict(derived)

    @property
    def cached_keys(self) -> tuple[str, ...]:
        """The token cache's keys, in its order."""
        return self._cached_keys

    @property
    def active_key(self) -> Optional[str]:
        """The active credential's cache key, or ``None``."""
        return self._active_key

    @property
    def derived(self) -> Mapping[str, str]:
        """The aliases given to legacy rows, by cache key, in the order given."""
        return dict(self._derived)

    def read(self, cache_key: str) -> CredentialRead:
        """The credential under ``cache_key``, with the one read of its token row.

        Args:
            cache_key: The credential's cache key.

        Returns:
            Its entry and its row, the row read on the first call only.
        """
        known = self._reads.get(cache_key)
        if known is None:
            entry = entry_for(cache_key, self._prefs.get(cache_key), self._active_key)
            known = read_credential(self._tokens, entry)
            self._reads[cache_key] = known
        return known

    def active(self) -> Optional[CredentialRead]:
        """The active credential, or ``None`` when none is active.

        Returns:
            Its read.
        """
        if self._active_key is None:
            return None
        return self.read(self._active_key)

    def named(self, alias: str) -> CredentialRead:
        """The credential ``alias`` names, by the rules of ``resolve_alias``.

        The credentials are read in the order of the preferences rows, up to
        the one the alias names.

        Args:
            alias: The alias the operator typed.

        Returns:
            Its read.

        Raises:
            AliasResolutionError: If no credential carries ``alias``.
        """
        entries = (self.read(key).entry for key in self._prefs)
        return self.read(resolve_alias(alias, entries).cache_key)

    def cached(self) -> list[CredentialRead]:
        """Every credential the token cache holds, in its order.

        Returns:
            One read per cached key.
        """
        return [self.read(key) for key in self._cached_keys]

    def offered(self) -> list[CredentialRead]:
        """The cached credentials that are configured, as the login picker offers them.

        Returns:
            One read per cached key with a preferences row.
        """
        return [self.read(key) for key in self._cached_keys if key in self._prefs]

    def configured(self) -> list[CredentialRead]:
        """Every configured credential, cached ones first, each with its read.

        A credential is configured once it has a preferences row, whether or
        not it still holds a token. Scanning the token cache alone hides rows
        whose tokens were cleared or never minted — and the store's own
        per-environment singleton rule counts those rows, so a guard that
        misses them lets the flow walk into a rejection it cannot recover
        from.

        Returns:
            One read per cached key, then per key with only a preferences row.
        """
        return list(self._configured())

    def in_environment(self, environment: str) -> Optional[CredentialRead]:
        """The first configured credential of a named environment, or ``None``.

        Args:
            environment: ``sand`` or ``prod``.

        Returns:
            Its read; credentials after it are not read.
        """
        return next(
            (
                read
                for read in self._configured()
                if read.entry.environment == environment
            ),
            None,
        )

    def others(self, excluded: Collection[str]) -> list[CredentialRead]:
        """Every configured credential but those under ``excluded`` keys.

        Args:
            excluded: The cache keys to leave out, unread.

        Returns:
            One read per remaining configured key, cached ones first.
        """
        return [
            self.read(key) for key in self._configured_keys() if key not in excluded
        ]

    def _configured(self) -> Iterator[CredentialRead]:
        return (self.read(key) for key in self._configured_keys())

    def _configured_keys(self) -> list[str]:
        cached = set(self._cached_keys)
        prefs_only = [key for key in self._prefs if key not in cached]
        return [*self._cached_keys, *prefs_only]
