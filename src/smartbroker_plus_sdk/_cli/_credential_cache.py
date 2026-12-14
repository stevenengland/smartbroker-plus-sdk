"""The CLI's one way to the cached credentials: read them, then migrate, then write.

A cache directory an older ``sbplus`` wrote can hold the preference and
active-pointer files under their pre-PRD-old#397 names, and preference rows
without an alias. Bringing such a cache up to date is CLI policy, and this
module owns all of it: which alias a legacy row gets (derived from its base
URL, suffixed ``-2``, ``-3``, … on collision), writing those aliases back,
renaming the legacy files and announcing each new alias on stderr.

Reading and migrating are separate steps. :meth:`CredentialCache.read`
changes nothing: it returns a :class:`CacheView` in which legacy rows already
carry the aliases they will get, so a command resolves, checks and reports
the same names whether or not it goes on to migrate. Migrating writes what
the view derived and returns the :class:`CredentialStores` the command acts
through; nothing else hands them out, so a command cannot write before it
has migrated.

There are two ways to migrate. :meth:`CredentialCache.migrate` takes, beside
the view, the targets the command's selector and secret checks produced, so
a command that checks a selector (``auth logout``, ``auth refresh``,
``auth status`` and the data commands, through ``make_client``) can reach its
stores only once those checks have passed and nothing is persisted before
them. :meth:`CredentialCache.migrate_unchecked` is for the commands that
check no selector (``auth list``, ``auth status --all``, ``auth login``,
``auth use``) and migrate before their first write. The first three migrate
right after reading, even with an empty token cache.
"""

import dataclasses
import logging
import sys
from pathlib import Path
from typing import Mapping, Sequence, Union

from smartbroker_plus_sdk import FileTokenCache, resolve_cache_dir
from smartbroker_plus_sdk._auth._active_credential._active_credential_file import (
    ActiveCredentialFile,
)
from smartbroker_plus_sdk._auth._credential_prefs import (
    CredentialPreferences,
    CredentialPreferencesStore,
)
from smartbroker_plus_sdk._cli._cache_view import CacheView
from smartbroker_plus_sdk._cli._checked_target import CheckedTarget
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._credential import (
    Credential,
    derive_alias_from_base_url,
    entry_for,
    key_for,
    next_free_alias,
    redacted_url,
)
from smartbroker_plus_sdk._cli._credential_stores import CredentialStores
from smartbroker_plus_sdk._cli._prepared_credential import PreparedCredential

logger = logging.getLogger(__name__)


class CredentialCache:
    """One command's access to a cache directory's credentials.

    Builds the token cache, the active pointer and the preferences store once.

    Args:
        cache_dir: The cache directory.
    """

    def __init__(self, cache_dir: Path) -> None:
        self._stores = CredentialStores(
            tokens=FileTokenCache(cache_dir),
            active=ActiveCredentialFile(cache_dir),
            prefs=CredentialPreferencesStore(cache_dir),
        )

    def read(self) -> CacheView:
        """Read the token keys, the active pointer and the preferences, changing nothing.

        The token cache is listed first, so the view never names an active
        credential or a preferences row older than the keys it lists.

        Returns:
            The view, legacy rows aliased in memory.
        """
        stores = self._stores
        cached_keys = stores.tokens.keys()
        active = stores.active.load()
        active_key = (
            None
            if active is None
            else key_for(
                Credential(base_url=active.base_url, client_id=active.client_id)
            )
        )
        rows, claims = stores.prefs.load_rows()
        prefs, derived = _with_derived_aliases(rows)
        return CacheView(stores.tokens, cached_keys, active_key, prefs, derived, claims)

    def migrate(
        self,
        view: CacheView,
        checked: Sequence[Union[CheckedTarget, PreparedCredential]],
    ) -> CredentialStores:
        """Migrate once a command's checks have passed, and hand out the stores.

        Args:
            view: What this command read, through :meth:`read`.
            checked: What the command's selector and secret checks produced
                for the credentials it acts on. Nothing here reads it: a
                command cannot hold it before its checks have passed, so it
                cannot migrate before them.

        Returns:
            The stores the command acts through.
        """
        return self._migrate(view)

    def migrate_unchecked(self, view: CacheView) -> CredentialStores:
        """Migrate for a command that checks no selector, and hand out the stores.

        Args:
            view: What this command read, through :meth:`read`.

        Returns:
            The stores the command acts through.
        """
        return self._migrate(view)

    def _migrate(self, view: CacheView) -> CredentialStores:
        """Bring the cache up to what ``view`` derived.

        Renames the legacy files, writes back the aliases the view gave legacy
        rows and announces each alias written on stderr, its cache key without
        URL userinfo. The alias write is best effort: an unwritable cache
        directory is logged as a warning, and the command goes on with the
        aliases the view holds in memory, which are then the ones announced.
        """
        stores = self._stores
        stores.active.rename_legacy_file()
        stores.prefs.rename_legacy_file()
        derived = view.derived
        written = _write_aliases(stores.prefs, derived) if derived else {}
        for key, alias in written.items():
            print(f"migrated: {_shown(key)} → alias '{alias}'", file=sys.stderr)
        return stores


def open_credential_cache(ctx: CliContext) -> CredentialCache:
    """Open the cache directory the CLI context names.

    Args:
        ctx: The CLI context.

    Returns:
        The command's access to its credentials.
    """
    return CredentialCache(resolve_cache_dir(flag_value=ctx.cache_dir))


def _with_derived_aliases(
    rows: dict[str, CredentialPreferences],
) -> tuple[dict[str, CredentialPreferences], dict[str, str]]:
    """Give every row without an alias the one the migration writes back.

    The alias derives from the base URL in the row's key: ``sand`` / ``prod``
    for the canonical servers, else the hostname. The first row to claim a
    name keeps it bare; later ones get the first free ``-2``, ``-3``, …, and
    rows aliased before pin their names.

    Returns:
        The rows, legacy ones aliased, and the aliases given, by key.
    """
    taken = {row.alias for row in rows.values() if row.alias is not None}
    aliased = dict(rows)
    derived: dict[str, str] = {}
    for key, row in rows.items():
        if row.alias is not None:
            continue
        base_url = entry_for(key, None, None).base_url
        alias = next_free_alias(derive_alias_from_base_url(base_url), taken)
        taken.add(alias)
        aliased[key] = dataclasses.replace(row, alias=alias)
        derived[key] = alias
    return aliased, derived


def _write_aliases(
    prefs: CredentialPreferencesStore, aliases: Mapping[str, str]
) -> Mapping[str, str]:
    """Write ``aliases`` back; the ones written, or all of them if none could be."""
    try:
        return prefs.write_aliases(aliases)
    except OSError:
        logger.warning(
            "Could not persist migrated aliases to %s; "
            "the migrated view is in-memory only for this run",
            prefs.path,
        )
        return aliases


def _shown(cache_key: str) -> str:
    entry = entry_for(cache_key, None, None)
    return key_for(Credential(redacted_url(entry.base_url), entry.client_id))
