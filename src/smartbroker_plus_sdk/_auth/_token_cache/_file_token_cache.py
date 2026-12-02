"""File-backed token cache using a single JSON file."""

import json
import logging
import os
import stat
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Optional, Union

from smartbroker_plus_sdk._auth._token_cache._cache_file_lock import (
    cache_file_lock,
)
from smartbroker_plus_sdk._auth._token_cache._cached_token import (
    CachedToken,
)
from smartbroker_plus_sdk._auth._token_cache._replace_outcome import (
    ReplaceOutcome,
)
from smartbroker_plus_sdk._auth._token_cache._token_cache import TokenCache
from smartbroker_plus_sdk._auth._token_cache._unparsable_row import UnparsableRow

logger = logging.getLogger(__name__)

_FILENAME = "tokens.json"
_LOCK_FILENAME = "tokens.json.lock"
_DIR_MODE = 0o700
_FILE_MODE = stat.S_IRUSR | stat.S_IWUSR  # 0600

Row = Union[CachedToken, UnparsableRow, None]


class FileTokenCache(TokenCache):
    """Persist tokens as JSON in a single file on disk.

    Args:
        cache_dir: Directory that will contain ``tokens.json``.
    """

    def __init__(self, cache_dir: Path) -> None:
        self._cache_dir = cache_dir
        self._path = cache_dir / _FILENAME
        self._lock_path = cache_dir / _LOCK_FILENAME

    def load(self, key: str) -> Optional[CachedToken]:
        """Load a token from the JSON file.

        Args:
            key: Logical cache key.

        Returns:
            The deserialized token, or ``None`` on any failure.
        """
        row = self.read_row(key)
        return row if isinstance(row, CachedToken) else None

    def read_row(self, key: str) -> Row:
        """Read the row under ``key`` once, telling its three states apart.

        One read of the cache file decides the answer, so a row another
        process removes meanwhile reads as missing, never as unparsable.
        Like :meth:`load` it takes no lock.

        Args:
            key: Logical cache key.

        Returns:
            The token the row holds, ``UnparsableRow.ROW`` when the row is
            there but holds no token, or ``None`` when there is no row.
        """
        return _row_in(self._read_store(), key)

    def save(self, key: str, token: CachedToken) -> None:
        """Save a token atomically, keeping rows other writers save meanwhile.

        Args:
            key: Logical cache key.
            token: Token to persist.
        """
        with self._locked():
            store = self._read_store()
            store[key] = token.to_dict()
            self._write_store(store)

    def _replace_if(
        self,
        key: str,
        token: CachedToken,
        *,
        expected_access_token: Optional[str],
    ) -> ReplaceOutcome:
        """Save ``token`` only over a row that is still there, and as expected.

        The check and the write happen under one lock, so no other writer
        can commit between them. A missing row is never recreated. Internal:
        the CLI commits a refresh this way so that it never undoes a newer
        row another process saved, nor brings back a logged-out one.

        Args:
            key: Logical cache key.
            token: Token to persist.
            expected_access_token: The access token the row must still hold,
                or ``None`` to write over whatever the row holds.

        Returns:
            Whether ``token`` was saved, and if not, whether the row changed
            or is gone.
        """
        with self._locked():
            store = self._read_store()
            current = store.get(key)
            if current is None:
                return ReplaceOutcome.ROW_GONE
            if expected_access_token is not None and (
                current.get("access_token") != expected_access_token
            ):
                return ReplaceOutcome.ROW_CHANGED
            store[key] = token.to_dict()
            self._write_store(store)
            return ReplaceOutcome.SAVED

    def delete(self, key: str) -> None:
        """Remove a key from the cache file. Missing keys are ignored.

        Args:
            key: Logical cache key.
        """
        if not self._path.exists():
            # A row saved after this check was not this call's to delete.
            return
        with self._locked():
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

    @contextmanager
    def _locked(self) -> Iterator[None]:
        self._prepare_dir()
        with cache_file_lock(self._lock_path):
            yield

    def _prepare_dir(self) -> None:
        self._cache_dir.mkdir(parents=True, exist_ok=True, mode=_DIR_MODE)
        os.chmod(self._cache_dir, _DIR_MODE)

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
        encoded = json.dumps(store, indent=2).encode("utf-8")
        fd, tmp_path = tempfile.mkstemp(
            dir=str(self._cache_dir),
            suffix=".tmp",
        )
        try:
            try:
                os.write(fd, encoded)
            finally:
                # Closed exactly once: probing the number later could hit a
                # descriptor another thread has opened since, such as its lock.
                os.close(fd)
            os.chmod(tmp_path, _FILE_MODE)
            os.replace(tmp_path, str(self._path))
        except BaseException:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
            raise


def _row_in(store: dict[str, dict[str, object]], key: str) -> Row:
    """Classify ``key``'s row in a store already read: the one rule for it."""
    entry = store.get(key)
    if entry is None:
        return None
    try:
        return CachedToken.from_dict(entry)
    except (ValueError, TypeError, KeyError):
        return UnparsableRow.ROW
