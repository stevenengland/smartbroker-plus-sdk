import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Optional

from smartbroker_plus_sdk._auth._active_credential._active_credential import (
    ActiveCredential,
)

logger = logging.getLogger(__name__)

_FILENAME = "active_credential.json"
_LEGACY_FILENAME = "active_account.json"
_DIR_MODE = 0o700


def _migrate_legacy_filename(cache_dir: Path) -> None:
    """One-shot rename of the pre-PRD-#397 active-credential filename.

    Pre-PRD installs persisted the active-credential pointer at
    ``active_account.json``. Post-PRD the canonical name is
    ``active_credential.json``. On first store init we rename the legacy
    file into place when only the legacy file exists; if both exist the
    new file wins and the legacy file is left in place for the operator
    to inspect.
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


class ActiveCredentialStore:
    """Persists the currently active credential pointer to disk."""

    def __init__(self, cache_dir: Path) -> None:
        if cache_dir.exists():
            _migrate_legacy_filename(cache_dir)
        self._path = cache_dir / _FILENAME

    def load(self) -> Optional[ActiveCredential]:
        """Load the active credential, or None if missing/corrupt."""
        if not self._path.exists():
            return None
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            logger.warning("Corrupt active credential file at %s", self._path)
            return None
        try:
            return ActiveCredential.from_dict(raw)
        except (ValueError, KeyError):
            logger.warning("Corrupt active credential file at %s", self._path)
            return None

    def save(self, credential: ActiveCredential) -> None:
        """Persist the active credential pointer."""
        self._path.parent.mkdir(parents=True, exist_ok=True, mode=_DIR_MODE)
        fd, staging_path = tempfile.mkstemp(
            dir=str(self._path.parent),
            suffix=".tmp",
        )
        try:
            self._write_and_move(fd, staging_path, credential)
        except BaseException:
            if os.path.exists(staging_path):
                os.unlink(staging_path)
            raise

    def clear(self) -> None:
        """Remove the active credential pointer. Idempotent."""
        self._path.unlink(missing_ok=True)

    @property
    def path(self) -> Path:
        """The path to the active credential file."""
        return self._path

    def _write_and_move(
        self,
        fd: int,
        staging_path: str,
        credential: ActiveCredential,
    ) -> None:
        with os.fdopen(fd, "w", encoding="utf-8") as fobj:
            json.dump(credential.to_dict(), fobj)
        os.replace(staging_path, str(self._path))
