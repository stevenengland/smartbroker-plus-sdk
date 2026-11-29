"""CredentialPreferencesStore — disk-backed store for per-credential preferences."""

import dataclasses
import json
import logging
import os
import stat
import sys
import tempfile
from pathlib import Path
from typing import Optional

from smartbroker_plus_sdk._auth._credential_prefs._credential_preferences import (
    CredentialPreferences,
)

logger = logging.getLogger(__name__)

_FILENAME = "credential_prefs.json"
_LEGACY_FILENAME = "account_prefs.json"
_DIR_MODE = 0o700
_FILE_MODE = stat.S_IRUSR | stat.S_IWUSR  # 0o600


def _migrate_legacy_filename(cache_dir: Path) -> None:
    """One-shot rename of the pre-PRD-#397 credential-prefs filename.

    Pre-PRD installs persisted prefs at ``account_prefs.json``. Post-PRD
    the canonical name is ``credential_prefs.json``. On first store init
    we rename the legacy file into place when only the legacy file
    exists; if both exist the new file wins and the legacy file is left
    in place for the operator to inspect.
    """
    legacy = cache_dir / _LEGACY_FILENAME
    target = cache_dir / _FILENAME
    if legacy.exists() and not target.exists():
        try:
            legacy.rename(target)
        except OSError:
            logger.warning(
                "Could not migrate %s → %s; legacy file left in place",
                legacy,
                target,
            )
        else:
            logger.info("migrated %s → %s", legacy, target)


def _derive_alias_for_key(key: str) -> str:
    """Derive an alias for a legacy prefs row from its cache key.

    The cache key shape is ``<base_url>|<client_id>``; we extract
    ``base_url`` and route through ``derive_alias_from_base_url``. The
    helper lives in ``_cli/_credential.py`` next to the canonical
    sand/prod URL map — importing it here keeps the derivation rule in
    one place rather than duplicating the URL constants in the auth
    layer.
    """
    from smartbroker_plus_sdk._cli._credential import derive_alias_from_base_url

    base_url = key.split("|", 1)[0]
    return derive_alias_from_base_url(base_url)


def _has_legacy_rows(rows: dict[str, CredentialPreferences]) -> bool:
    return any(row.alias is None for row in rows.values())


def _migrate_legacy_aliases(
    rows: dict[str, CredentialPreferences],
) -> list[tuple[str, str]]:
    """Backfill ``alias`` for every row with ``alias is None``.

    Mutates ``rows`` in place: each legacy row is replaced with a
    refreshed dataclass carrying the derived (and possibly
    collision-suffixed) alias. Returns the list of newly-derived
    ``(key, alias)`` pairs in the order they were assigned, for the
    caller to announce on stderr.

    Collision policy: the first row to claim a given alias keeps the
    bare name; subsequent rows that derive to the same alias get
    ``-2``, ``-3``, … . Rows that were already aliased before the call
    pin their existing names. The suffix rule is shared with the login
    prompt, so the import is function-level for the same reason as
    ``_derive_alias_for_key``'s: ``_cli._credential`` imports from this
    package, and a module-level import would close the cycle.
    """
    from smartbroker_plus_sdk._cli._credential import next_free_alias

    taken: set[str] = {row.alias for row in rows.values() if row.alias is not None}
    migrated: list[tuple[str, str]] = []
    for key, row in list(rows.items()):
        if row.alias is not None:
            continue
        derived = _derive_alias_for_key(key)
        alias = next_free_alias(derived, taken)
        taken.add(alias)
        rows[key] = dataclasses.replace(row, alias=alias)
        migrated.append((key, alias))
    return migrated


def _announce_migrations(
    pairs: list[tuple[str, str]],
    already_announced: set[str],
) -> None:
    for key, alias in pairs:
        if key in already_announced:
            continue
        already_announced.add(key)
        print(f"migrated: {key} → alias '{alias}'", file=sys.stderr)


def _assert_singleton(
    key: str,
    prefs: CredentialPreferences,
    store: dict[str, object],
) -> None:
    """Refuse a new named-environment row while another row claims that environment.

    Reads the raw rows, so a malformed row the parsed view drops still counts.
    """
    if prefs.environment is None or key in store:
        return
    for existing_key, existing_raw in store.items():
        if not isinstance(existing_raw, dict):
            continue
        if existing_raw.get("environment") == prefs.environment:
            raise ValueError(
                f"A {prefs.environment!r} credential already exists "
                f"(key {existing_key!r}). Only one credential per "
                "environment is allowed."
            )


class CredentialPreferencesStore:
    """Persists per-credential environment preferences as JSON on disk.

    The store uses a single flat JSON file keyed by ``key_for(credential)``
    (``base_url|client_id``). Pre-PRD-#397 installs persisted to
    ``account_prefs.json``; the file is migrated in place to
    ``credential_prefs.json`` on first store init.

    Args:
        cache_dir: Directory that will contain ``credential_prefs.json``.
    """

    def __init__(self, cache_dir: Path) -> None:
        if cache_dir.exists():
            _migrate_legacy_filename(cache_dir)
        self._cache_dir = cache_dir
        self._path = cache_dir / _FILENAME
        self._announced_migrations: set[str] = set()

    def load(self, key: str) -> Optional[CredentialPreferences]:
        """Load preferences for the given credential key.

        Delegates to ``load_all`` so a single-key read observes exactly
        the same lazy-migrated view as a bulk read. Reading one key at a
        time must not expose a legacy ``alias=None`` row that a later
        bulk read would migrate — callers that decided against the
        unmigrated view raced the migration and drew the wrong
        conclusion.

        Args:
            key: Cache key (``base_url|client_id``).

        Returns:
            The stored preferences, or None if the file is missing, corrupt,
            or the entry is malformed.  Never raises.
        """
        return self.load_all().get(key)

    def load_all(self) -> dict[str, CredentialPreferences]:
        """Load every preferences row, lazy-migrating legacy ``alias=None`` entries.

        For each row whose ``alias`` is None, derive an alias from the row's
        base URL (which is the ``base_url`` portion of the cache key, before
        the ``|``). Sand/prod base URLs map to ``"sand"`` / ``"prod"``;
        every other base URL maps to its hostname. On collision with an
        already-taken alias (either an existing aliased row or one assigned
        earlier in this same migration pass), append ``-2``, ``-3``, … until
        a free name is found.

        The mutated store is persisted back to disk in the same call, on a
        best-effort basis: an unwritable cache directory is logged as a
        warning and the migrated rows are returned anyway, so a read-only
        command never fails over a write it did not ask for. A
        single stderr line per newly-derived alias is emitted on first load
        (``migrated: <key> → alias '<alias>'``); subsequent ``load_all()``
        invocations on the same store instance emit nothing for keys that
        have already been announced.

        Returns:
            Dict mapping cache key to its (possibly migrated)
            ``CredentialPreferences``. Malformed entries are silently
            dropped per the existing ``load`` behaviour.
        """
        raw_store = self._read_store()
        rows: dict[str, CredentialPreferences] = {}
        for key, entry in raw_store.items():
            if not isinstance(entry, dict):
                continue
            try:
                rows[key] = CredentialPreferences.from_dict(entry)
            except (TypeError, ValueError, KeyError):
                logger.warning("Malformed credential_prefs entry for key %r", key)

        if not _has_legacy_rows(rows):
            return rows

        migrated = _migrate_legacy_aliases(rows)
        try:
            self._persist_migrated(rows, raw_store)
        except OSError:
            logger.warning(
                "Could not persist migrated aliases to %s; "
                "the migrated view is in-memory only for this run",
                self._path,
            )
        _announce_migrations(migrated, self._announced_migrations)
        return rows

    def save(self, key: str, prefs: CredentialPreferences) -> None:
        """Persist preferences for the given credential key.

        Writes atomically via a temp file.  Directory is created with mode
        ``0700``; file is written with mode ``0600``.

        Args:
            key: Cache key (``base_url|client_id``).
            prefs: Preferences to store.

        Raises:
            ValueError: When adding a new named-environment key (sand or prod)
                while a different key for the same environment already exists.
        """
        store = self._read_store()
        _assert_singleton(key, prefs, store)
        store[key] = prefs.to_dict()
        self._write_store(store)

    def check_admission(self, key: str, prefs: CredentialPreferences) -> None:
        """Refuse exactly what ``save`` would refuse, writing nothing.

        Lets a caller turn a login away before it spends the user's browser
        round trip on a row the store will not take. The check reads the
        file once and reserves nothing: a row another process writes before
        ``save`` can still make ``save`` refuse, after the token is cached.

        Args:
            key: Cache key (``base_url|client_id``).
            prefs: Preferences the caller means to save.

        Raises:
            ValueError: When ``save(key, prefs)`` would raise it.
        """
        _assert_singleton(key, prefs, self._read_store())

    def delete(self, key: str) -> None:
        """Remove preferences for the given credential key, if present.

        Args:
            key: Cache key (``base_url|client_id``).
        """
        store = self._read_store()
        if key not in store:
            return
        store.pop(key)
        self._write_store(store)

    def _persist_migrated(
        self,
        rows: dict[str, CredentialPreferences],
        raw_store: dict[str, object],
    ) -> None:
        """Serialize migrated rows back into ``raw_store`` and flush to disk.

        Preserves any opaque keys in ``raw_store`` that ``load_all`` filtered
        out (e.g. malformed entries) so the migration write does not destroy
        them — they remain on disk as-is for a future repair.
        """
        for key, row in rows.items():
            raw_store[key] = row.to_dict()
        self._write_store(raw_store)

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _read_store(self) -> dict[str, object]:
        if not self._path.exists():
            return {}
        try:
            raw = self._path.read_text(encoding="utf-8")
        except OSError:
            logger.warning(
                "Unreadable credential_prefs at %s; treating as empty", self._path
            )
            return {}
        try:
            loaded = json.loads(raw)
        except json.JSONDecodeError:
            logger.warning(
                "Corrupt credential_prefs at %s; treating as empty", self._path
            )
            return {}
        if not isinstance(loaded, dict):
            return {}
        return dict(loaded)

    def _write_store(self, store: dict[str, object]) -> None:
        self._cache_dir.mkdir(parents=True, exist_ok=True, mode=_DIR_MODE)
        os.chmod(self._cache_dir, _DIR_MODE)

        fd, tmp_path = tempfile.mkstemp(
            dir=str(self._cache_dir),
            suffix=".tmp",
        )
        try:
            self._flush_and_replace(fd, tmp_path, store)
        except BaseException:
            _cleanup_temp(fd, tmp_path)
            raise

    def _flush_and_replace(
        self,
        fd: int,
        tmp_path: str,
        store: dict[str, object],
    ) -> None:
        encoded = json.dumps(store, indent=2).encode("utf-8")
        os.write(fd, encoded)
        os.close(fd)
        os.chmod(tmp_path, _FILE_MODE)
        os.replace(tmp_path, str(self._path))


def _cleanup_temp(fd: int, tmp_path: str) -> None:
    _try_close_fd(fd)
    if os.path.exists(tmp_path):
        os.unlink(tmp_path)


def _try_close_fd(fd: int) -> None:
    try:
        os.fstat(fd)
    except OSError:
        return
    os.close(fd)
