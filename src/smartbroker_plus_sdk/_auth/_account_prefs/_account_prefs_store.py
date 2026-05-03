"""AccountPreferencesStore — disk-backed store for per-account preferences."""

import json
import logging
import os
import stat
import tempfile
from pathlib import Path
from typing import Optional

from smartbroker_plus_sdk._auth._account_prefs._account_preferences import (
    AccountPreferences,
)

logger = logging.getLogger(__name__)

_FILENAME = "account_prefs.json"
_DIR_MODE = 0o700
_FILE_MODE = stat.S_IRUSR | stat.S_IWUSR  # 0o600


class AccountPreferencesStore:
    """Persists per-account environment preferences as JSON on disk.

    The store uses a single flat JSON file keyed by ``cache_key_for(account)``
    (``base_url|client_id``).

    Args:
        cache_dir: Directory that will contain ``account_prefs.json``.
    """

    def __init__(self, cache_dir: Path) -> None:
        self._cache_dir = cache_dir
        self._path = cache_dir / _FILENAME

    def load(self, key: str) -> Optional[AccountPreferences]:
        """Load preferences for the given account key.

        Args:
            key: Cache key (``base_url|client_id``).

        Returns:
            The stored preferences, or None if the file is missing, corrupt,
            or the entry is malformed.  Never raises.
        """
        store = self._read_store()
        entry = store.get(key)
        if entry is None:
            return None
        if not isinstance(entry, dict):
            return None
        try:
            return AccountPreferences.from_dict(entry)
        except (TypeError, ValueError, KeyError):
            logger.warning("Malformed account_prefs entry for key %r", key)
            return None

    def save(self, key: str, prefs: AccountPreferences) -> None:
        """Persist preferences for the given account key.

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
        self._assert_singleton(key, prefs, store)
        store[key] = prefs.to_dict()
        self._write_store(store)

    def delete(self, key: str) -> None:
        """Remove preferences for the given account key, if present.

        Args:
            key: Cache key (``base_url|client_id``).
        """
        store = self._read_store()
        if key not in store:
            return
        store.pop(key)
        self._write_store(store)

    def _assert_singleton(
        self,
        key: str,
        prefs: AccountPreferences,
        store: dict[str, object],
    ) -> None:
        if prefs.environment is None or key in store:
            return
        for existing_key, existing_raw in store.items():
            if not isinstance(existing_raw, dict):
                continue
            if existing_raw.get("environment") == prefs.environment:
                raise ValueError(
                    f"A {prefs.environment!r} account already exists "
                    f"(key {existing_key!r}). Only one account per "
                    "environment is allowed."
                )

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
                "Unreadable account_prefs at %s; treating as empty", self._path
            )
            return {}
        try:
            loaded = json.loads(raw)
        except json.JSONDecodeError:
            logger.warning("Corrupt account_prefs at %s; treating as empty", self._path)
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
