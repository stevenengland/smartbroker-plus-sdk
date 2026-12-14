"""The active-credential pointer on disk, read without changing anything."""

import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Optional

from smartbroker_plus_sdk._auth._active_credential._active_credential import (
    ActiveCredential,
)
from smartbroker_plus_sdk._auth._legacy_filename import LegacyFilename

logger = logging.getLogger(__name__)

_FILENAMES = LegacyFilename(
    current="active_credential.json", legacy="active_account.json"
)
_DIR_MODE = 0o700


class ActiveCredentialFile:
    """Reads and writes the active credential pointer.

    Reading changes nothing: while only the file an older ``sbplus`` wrote is
    there, :meth:`load` reads that one, and :meth:`rename_legacy_file` moves
    it into place when the caller migrates.

    Args:
        cache_dir: Directory that holds ``active_credential.json``.
    """

    def __init__(self, cache_dir: Path) -> None:
        self._cache_dir = cache_dir
        self._path = cache_dir / _FILENAMES.current

    def load(self) -> Optional[ActiveCredential]:
        """Load the active credential, or None if missing/corrupt."""
        path = _FILENAMES.read_path(self._cache_dir)
        if not path.exists():
            return None
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            logger.warning("Corrupt active credential file at %s", path)
            return None
        try:
            return ActiveCredential.from_dict(raw)
        except (ValueError, KeyError):
            logger.warning("Corrupt active credential file at %s", path)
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
        """Remove the active credential pointer. Idempotent.

        A pointer an older ``sbplus`` left under the legacy name goes too:
        :meth:`load` reads that file once the current one is gone, so a
        cleared pointer would otherwise come back from it.
        """
        self._path.unlink(missing_ok=True)
        (self._cache_dir / _FILENAMES.legacy).unlink(missing_ok=True)

    def rename_legacy_file(self) -> None:
        """Move a pre-PRD-old#397 ``active_account.json`` into place, best effort."""
        _FILENAMES.rename(self._cache_dir)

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
