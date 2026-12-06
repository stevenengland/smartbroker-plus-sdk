"""File-backed token cache using a single JSON file."""

import json
import logging
import os
import stat
import tempfile
from collections.abc import Callable, Iterator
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
        Like :meth:`load` it takes no lock. It is not part of the
        ``TokenCache`` interface, and :meth:`load` delegates to it.

        Args:
            key: Logical cache key.

        Returns:
            The token the row holds, ``UnparsableRow.ROW`` when the row is
            there but holds no token, or ``None`` when there is no row.
        """
        return _row_in(_read_store(self._path), key)

    def save(self, key: str, token: CachedToken) -> None:
        """Save a token atomically, keeping rows other writers save meanwhile.

        Args:
            key: Logical cache key.
            token: Token to persist.
        """
        with self._locked():
            store = _read_store(self._path)
            store[key] = token.to_dict()
            self._write_store(store)

    def delete(self, key: str) -> None:
        """Remove a key from the cache file. Missing keys are ignored.

        Args:
            key: Logical cache key.
        """
        if not self._path.exists():
            # A row saved after this check was not this call's to delete.
            return
        with self._locked():
            store = _read_store(self._path)
            if key not in store:
                return
            store.pop(key)
            self._write_store(store)

    def keys(self) -> list[str]:
        """Return all keys in the cache.

        Like :meth:`load` it takes no lock.

        Returns:
            List of stored key names.
        """
        return list(_read_store(self._path).keys())

    def _replace_if(
        self,
        key: str,
        token: CachedToken,
        *,
        expected_access_token: Optional[str],
        expected_binding: Optional[CachedToken] = None,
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
            expected_binding: A token whose issuer, environment and alias the
                row must still carry, or ``None`` to accept any binding.

        Returns:
            Whether ``token`` was saved, and if not, whether the row changed
            or is gone.
        """
        with self._locked():
            store = _read_store(self._path)
            current = store.get(key)
            if current is None:
                return ReplaceOutcome.ROW_GONE
            if expected_access_token is not None and (
                current.get("access_token") != expected_access_token
            ):
                return ReplaceOutcome.ROW_CHANGED
            if expected_binding is not None and not _binds_like(
                current, expected_binding
            ):
                return ReplaceOutcome.ROW_CHANGED
            store[key] = token.to_dict()
            self._write_store(store)
            return ReplaceOutcome.SAVED

    def _remove_if(
        self,
        key: str,
        *,
        expected: Union[CachedToken, UnparsableRow],
        before_removal: Callable[[], None],
    ) -> ReplaceOutcome:
        """Remove the row only while it still reads as ``expected``.

        The check, ``before_removal`` and the removal happen under one lock,
        so no other writer can commit between them. Internal: the CLI's
        logout removes the row it read this way, so it never removes a newer
        login another process saved after that read.

        Args:
            key: Logical cache key.
            expected: The row as the caller read it, parsed: a token, compared
                whole, binding included, or ``UnparsableRow.ROW``.
            before_removal: Runs once the row is found as expected, right
                before it is removed; it raises to keep the row.

        Returns:
            ``SAVED`` when the row was removed, otherwise whether it had
            changed or was gone already.
        """
        with self._locked():
            store = _read_store(self._path)
            current = _row_in(store, key)
            if current is None:
                return ReplaceOutcome.ROW_GONE
            if current != expected:
                return ReplaceOutcome.ROW_CHANGED
            before_removal()
            store.pop(key)
            self._write_store(store)
            return ReplaceOutcome.SAVED

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @contextmanager
    def _locked(self) -> Iterator[None]:
        _prepare_dir(self._cache_dir)
        with cache_file_lock(self._lock_path):
            yield

    def _write_store(self, store: dict[str, dict[str, object]]) -> None:
        encoded = json.dumps(store, indent=2).encode("utf-8")
        fd, tmp_path = tempfile.mkstemp(
            dir=str(self._cache_dir),
            suffix=".tmp",
        )
        try:
            _commit_temp(fd, tmp_path, encoded, self._path)
        except BaseException:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
            raise


def _read_store(path: Path) -> dict[str, dict[str, object]]:
    if not path.exists():
        return {}
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        logger.warning(
            "Unreadable token cache at %s; treating as empty",
            path,
        )
        return {}
    return _parse_json(raw, path)


def _prepare_dir(cache_dir: Path) -> None:
    cache_dir.mkdir(parents=True, exist_ok=True, mode=_DIR_MODE)
    os.chmod(cache_dir, _DIR_MODE)


def _parse_json(raw: str, path: Path) -> dict[str, dict[str, object]]:
    try:
        loaded = json.loads(raw)
    except json.JSONDecodeError:
        logger.warning(
            "Corrupt token cache at %s; treating as empty",
            path,
        )
        return {}
    if not isinstance(loaded, dict):
        return {}
    return dict(loaded)


def _commit_temp(fd: int, tmp_path: str, encoded: bytes, path: Path) -> None:
    # The stream closes the descriptor exactly once: probing the number later
    # could hit a descriptor another thread has opened since, such as its lock.
    with os.fdopen(fd, "wb") as stream:
        stream.write(encoded)
    os.chmod(tmp_path, _FILE_MODE)
    os.replace(tmp_path, str(path))


def _row_in(store: dict[str, dict[str, object]], key: str) -> Row:
    """Classify ``key``'s row in a store already read: the one rule for it."""
    entry = store.get(key)
    if entry is None:
        return None
    try:
        return CachedToken.from_dict(entry)
    except (ValueError, TypeError, KeyError):
        return UnparsableRow.ROW


def _binds_like(entry: dict[str, object], expected: CachedToken) -> bool:
    """Whether ``entry`` still names the issuer, environment and alias ``expected`` does."""
    held = _row_in({"row": entry}, "row")
    if not isinstance(held, CachedToken):
        return False
    return (held.issuer, held.environment, held.alias) == (
        expected.issuer,
        expected.environment,
        expected.alias,
    )
