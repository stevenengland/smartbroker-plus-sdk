"""The SDK's public active-credential pointer, renaming a legacy file when built."""

from pathlib import Path
from typing import Optional

from smartbroker_plus_sdk._auth._active_credential._active_credential import (
    ActiveCredential,
)
from smartbroker_plus_sdk._auth._active_credential._active_credential_file import (
    ActiveCredentialFile,
)


class ActiveCredentialStore:
    """Persists the currently active credential pointer to disk.

    Pre-PRD-old#397 installs persisted the pointer at ``active_account.json``.
    Building a store renames that file to ``active_credential.json`` when only
    the legacy file exists; if both exist the new file wins and the legacy
    file is left in place for the operator to inspect.

    Args:
        cache_dir: Directory that holds ``active_credential.json``.
    """

    def __init__(self, cache_dir: Path) -> None:
        self._pointer = ActiveCredentialFile(cache_dir)
        self._pointer.rename_legacy_file()

    def load(self) -> Optional[ActiveCredential]:
        """Load the active credential, or None if missing/corrupt."""
        return self._pointer.load()

    def save(self, credential: ActiveCredential) -> None:
        """Persist the active credential pointer."""
        self._pointer.save(credential)

    def clear(self) -> None:
        """Remove the active credential pointer. Idempotent."""
        self._pointer.clear()

    @property
    def path(self) -> Path:
        """The path to the active credential file."""
        return self._pointer.path
