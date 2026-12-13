"""The one rule for a store file that an older ``sbplus`` wrote under another name.

Pre-PRD-old#397 installs kept the active-credential pointer in
``active_account.json`` and the credential preferences in
``account_prefs.json``. A store reads the legacy file while only the legacy
file exists; once the current one exists it wins, and the legacy file is left
for the operator to inspect. Reading never renames: :meth:`LegacyFilename.rename`
moves the file into place when its caller decides to migrate.
"""

import dataclasses
import logging
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclasses.dataclass(frozen=True)
class LegacyFilename:
    """A store's file name and the name an older ``sbplus`` used for it.

    Attributes:
        current: The file name the store writes.
        legacy: The file name an older ``sbplus`` wrote.
    """

    current: str
    legacy: str

    def read_path(self, cache_dir: Path) -> Path:
        """The file a read takes its content from.

        Args:
            cache_dir: The directory holding the store's file.

        Returns:
            The legacy file while it is the only one there, else the
            current one.
        """
        if self._only_legacy(cache_dir):
            return cache_dir / self.legacy
        return cache_dir / self.current

    def rename(self, cache_dir: Path) -> None:
        """Move the legacy file into place while it is the only one there.

        Best effort: a rename the directory refuses is logged as a warning
        and the legacy file stays, which reads keep finding.

        Args:
            cache_dir: The directory holding the store's file.
        """
        if not self._only_legacy(cache_dir):
            return
        legacy = cache_dir / self.legacy
        target = cache_dir / self.current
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

    def _only_legacy(self, cache_dir: Path) -> bool:
        return (cache_dir / self.legacy).exists() and not (
            cache_dir / self.current
        ).exists()
