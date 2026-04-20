import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Optional

from smartbroker_plus_api._auth._active_account._active_account import ActiveAccount

logger = logging.getLogger(__name__)

_FILENAME = "active_account.json"
_DIR_MODE = 0o700


class ActiveAccountStore:
    """Persists the currently active account pointer to disk."""

    def __init__(self, cache_dir: Path) -> None:
        self._path = cache_dir / _FILENAME

    def load(self) -> Optional[ActiveAccount]:
        """Load the active account, or None if missing/corrupt."""
        if not self._path.exists():
            return None
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            logger.warning("Corrupt active account file at %s", self._path)
            return None
        try:
            return ActiveAccount.from_dict(raw)
        except (ValueError, KeyError):
            logger.warning("Corrupt active account file at %s", self._path)
            return None

    def save(self, account: ActiveAccount) -> None:
        """Persist the active account pointer."""
        self._path.parent.mkdir(parents=True, exist_ok=True, mode=_DIR_MODE)
        fd, staging_path = tempfile.mkstemp(
            dir=str(self._path.parent),
            suffix=".tmp",
        )
        try:
            self._write_and_move(fd, staging_path, account)
        except BaseException:
            if os.path.exists(staging_path):
                os.unlink(staging_path)
            raise

    def clear(self) -> None:
        """Remove the active account pointer. Idempotent."""
        self._path.unlink(missing_ok=True)

    @property
    def path(self) -> Path:
        """The path to the active account file."""
        return self._path

    def _write_and_move(
        self,
        fd: int,
        staging_path: str,
        account: ActiveAccount,
    ) -> None:
        with os.fdopen(fd, "w", encoding="utf-8") as fobj:
            json.dump(account.to_dict(), fobj)
        os.replace(staging_path, str(self._path))
