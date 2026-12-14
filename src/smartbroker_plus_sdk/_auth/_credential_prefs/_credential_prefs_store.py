"""CredentialPreferencesStore — disk-backed store for per-credential preferences."""

import dataclasses
import json
import logging
import os
import stat
import tempfile
from pathlib import Path
from typing import Mapping, Optional

from smartbroker_plus_sdk._auth._credential_prefs._credential_preferences import (
    CredentialPreferences,
)
from smartbroker_plus_sdk._auth._legacy_filename import LegacyFilename

logger = logging.getLogger(__name__)

_FILENAMES = LegacyFilename(
    current="credential_prefs.json", legacy="account_prefs.json"
)
_DIR_MODE = 0o700
_FILE_MODE = stat.S_IRUSR | stat.S_IWUSR  # 0o600


def _environment_claims(raw_store: dict[str, object]) -> dict[str, str]:
    """The named environment each raw row gives, a malformed row's included."""
    claims: dict[str, str] = {}
    for key, entry in raw_store.items():
        environment = entry.get("environment") if isinstance(entry, dict) else None
        if isinstance(environment, str):
            claims[key] = environment
    return claims


def _parse_rows(raw_store: dict[str, object]) -> dict[str, CredentialPreferences]:
    rows: dict[str, CredentialPreferences] = {}
    for key, entry in raw_store.items():
        if not isinstance(entry, dict):
            continue
        try:
            rows[key] = CredentialPreferences.from_dict(entry)
        except (TypeError, ValueError, KeyError):
            logger.warning("Malformed credential_prefs entry for key %r", key)
    return rows


def _read_json_object(path: Path) -> dict[str, object]:
    if not path.exists():
        return {}
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        logger.warning("Unreadable credential_prefs at %s; treating as empty", path)
        return {}
    try:
        loaded = json.loads(raw)
    except json.JSONDecodeError:
        logger.warning("Corrupt credential_prefs at %s; treating as empty", path)
        return {}
    if not isinstance(loaded, dict):
        return {}
    return dict(loaded)


class CredentialPreferencesStore:
    """Persists per-credential environment preferences as JSON on disk.

    The store uses a single flat JSON file keyed by ``key_for(credential)``
    (``base_url|client_id``). Reading changes nothing: rows come back as
    stored, an aliasless legacy row included, and while only the
    pre-PRD-old#397 ``account_prefs.json`` exists the store reads that file.
    Renaming it and backfilling aliases are separate writes,
    :meth:`rename_legacy_file` and :meth:`write_aliases`, which the caller
    that owns the migration policy invokes.

    Args:
        cache_dir: Directory that will contain ``credential_prefs.json``.
    """

    def __init__(self, cache_dir: Path) -> None:
        self._cache_dir = cache_dir
        self._path = cache_dir / _FILENAMES.current

    def load(self, key: str) -> Optional[CredentialPreferences]:
        """Load preferences for the given credential key.

        Args:
            key: Cache key (``base_url|client_id``).

        Returns:
            The stored preferences, or None if the file is missing, corrupt,
            or the entry is malformed.  Never raises.
        """
        return self.load_all().get(key)

    def load_all(self) -> dict[str, CredentialPreferences]:
        """Load every preferences row as stored, changing nothing.

        Returns:
            Dict mapping cache key to its ``CredentialPreferences``.
            Malformed entries are dropped; a legacy row keeps
            ``alias=None``.
        """
        return _parse_rows(self._read_store())

    def load_rows(self) -> tuple[dict[str, CredentialPreferences], dict[str, str]]:
        """Load every row and the environment every row names, from one read.

        A malformed row is dropped from the parsed rows but still names the
        environment it gives: the CLI's one-credential-per-environment rule
        counts it, so a row a newer or damaged writer left cannot be
        joined by a second credential for that environment.

        Returns:
            The parsed rows, as :meth:`load_all` returns them, and the
            environment each raw row names, by cache key.
        """
        raw_store = self._read_store()
        return _parse_rows(raw_store), _environment_claims(raw_store)

    def save(self, key: str, prefs: CredentialPreferences) -> None:
        """Persist preferences for the given credential key.

        Writes atomically via a temp file.  Directory is created with mode
        ``0700``; file is written with mode ``0600``. Whether a credential
        may claim a named environment is the CLI's rule, judged before its
        login commits; the store writes what it is given.

        Args:
            key: Cache key (``base_url|client_id``).
            prefs: Preferences to store.
        """
        store = self._read_store()
        store[key] = prefs.to_dict()
        _write_store(self._cache_dir, self._path, store)

    def delete(self, key: str) -> None:
        """Remove preferences for the given credential key, if present.

        Args:
            key: Cache key (``base_url|client_id``).
        """
        store = self._read_store()
        if key not in store:
            return
        store.pop(key)
        _write_store(self._cache_dir, self._path, store)

    @property
    def path(self) -> Path:
        """The path to the preferences file the store writes."""
        return self._path

    def rename_legacy_file(self) -> None:
        """Move a pre-PRD-old#397 ``account_prefs.json`` into place, best effort."""
        _FILENAMES.rename(self._cache_dir)

    def write_aliases(self, aliases: Mapping[str, str]) -> dict[str, str]:
        """Give each row ``aliases`` names its alias, if it still has none.

        A row that gained an alias meanwhile keeps it. Every parsed row is
        written back as the store serializes it; opaque keys the parse drops,
        such as malformed entries, stay on disk as they are for a future
        repair. Nothing is written when no row still needs its alias.

        Args:
            aliases: The alias for each legacy row, by cache key.

        Returns:
            The aliases written, by cache key, in the order given: the ones
            whose row still had none.

        Raises:
            OSError: If the file cannot be written.
        """
        raw_store = self._read_store()
        rows = _parse_rows(raw_store)
        pending = {
            key: alias
            for key, alias in aliases.items()
            if key in rows and rows[key].alias is None
        }
        if not pending:
            return pending
        for key, row in rows.items():
            alias = pending.get(key)
            if alias is not None:
                row = dataclasses.replace(row, alias=alias)
            raw_store[key] = row.to_dict()
        _write_store(self._cache_dir, self._path, raw_store)
        return pending

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _read_store(self) -> dict[str, object]:
        return _read_json_object(_FILENAMES.read_path(self._cache_dir))


def _write_store(cache_dir: Path, path: Path, store: dict[str, object]) -> None:
    cache_dir.mkdir(parents=True, exist_ok=True, mode=_DIR_MODE)
    os.chmod(cache_dir, _DIR_MODE)

    fd, tmp_path = tempfile.mkstemp(
        dir=str(cache_dir),
        suffix=".tmp",
    )
    try:
        _flush_and_replace(fd, tmp_path, store, path)
    except BaseException:
        _cleanup_temp(fd, tmp_path)
        raise


def _flush_and_replace(
    fd: int,
    tmp_path: str,
    store: dict[str, object],
    path: Path,
) -> None:
    encoded = json.dumps(store, indent=2).encode("utf-8")
    os.write(fd, encoded)
    os.close(fd)
    os.chmod(tmp_path, _FILE_MODE)
    os.replace(tmp_path, str(path))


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
