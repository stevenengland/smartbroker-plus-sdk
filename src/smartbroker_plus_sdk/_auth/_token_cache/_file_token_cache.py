"""File-backed token cache using a single JSON file."""

import json
import logging
import os
import stat
import tempfile
from pathlib import Path
from typing import Optional

from smartbroker_plus_sdk._auth._token_cache._cached_token import (
    CachedToken,
)
from smartbroker_plus_sdk._auth._token_cache._token_cache import TokenCache

logger = logging.getLogger(__name__)

_FILENAME = "tokens.json"
_DIR_MODE = 0o700
_FILE_MODE = stat.S_IRUSR | stat.S_IWUSR  # 0600


class FileTokenCache(TokenCache):
    """Persist tokens as JSON in a single file on disk.

    Args:
        cache_dir: Directory that will contain ``tokens.json``.
    """

    def __init__(self, cache_dir: Path) -> None:
        self._cache_dir = cache_dir
        self._path = cache_dir / _FILENAME

    def load(self, key: str) -> Optional[CachedToken]:
        """Load a token from the JSON file.

        Args:
            key: Logical cache key.

        Returns:
            The deserialized token, or ``None`` on any failure.
        """
        store = self._read_store()
        entry = store.get(key)
        if entry is None:
            return None
        try:
            return CachedToken.from_dict(entry)
        except (ValueError, TypeError, KeyError):
            return None

    def save(self, key: str, token: CachedToken) -> None:
        """Save a token atomically.

        Args:
            key: Logical cache key.
            token: Token to persist.
        """
        store = self._read_store()
        store[key] = token.to_dict()
        self._write_store(store)

    def delete(self, key: str) -> None:
        """Remove a key from the cache file. Missing keys are ignored.

        Args:
            key: Logical cache key.
        """
        store = self._read_store()
        if key not in store:
            return
        store.pop(key)
        self._write_store(store)

    def keys(self) -> list[str]:
        """Return all keys in the cache.

        Returns:
            List of stored key names.
        """
        return list(self._read_store().keys())

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _read_store(self) -> dict[str, dict[str, object]]:
        if not self._path.exists():
            return {}
        try:
            raw = self._path.read_text(encoding="utf-8")
        except OSError:
            logger.warning(
                "Unreadable token cache at %s; treating as empty",
                self._path,
            )
            return {}
        return self._parse_json(raw)

    def _parse_json(self, raw: str) -> dict[str, dict[str, object]]:
        try:
            loaded = json.loads(raw)
        except json.JSONDecodeError:
            logger.warning(
                "Corrupt token cache at %s; treating as empty",
                self._path,
            )
            return {}
        if not isinstance(loaded, dict):
            return {}
        return dict(loaded)

    def _write_store(
        self,
        store: dict[str, dict[str, object]],
    ) -> None:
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
        store: dict[str, dict[str, object]],
    ) -> None:
        encoded = json.dumps(store, indent=2).encode("utf-8")
        os.write(fd, encoded)
        os.close(fd)
        os.chmod(tmp_path, _FILE_MODE)
        os.replace(tmp_path, str(self._path))


def _cleanup_temp(fd: int, tmp_path: str) -> None:
    if _is_fd_open(fd):
        os.close(fd)
    if os.path.exists(tmp_path):
        os.unlink(tmp_path)


def _is_fd_open(fd: int) -> bool:
    try:
        os.fstat(fd)
    except OSError:
        return False
    return True
