"""The stores a command writes through, handed out only once the cache is migrated."""

import dataclasses

from smartbroker_plus_sdk import FileTokenCache
from smartbroker_plus_sdk._auth._active_credential._active_credential_file import (
    ActiveCredentialFile,
)
from smartbroker_plus_sdk._auth._credential_prefs import CredentialPreferencesStore


@dataclasses.dataclass(frozen=True)
class CredentialStores:
    """The token cache, the active pointer and the preferences of one cache directory.

    ``CredentialCache.migrate`` returns these and is the only way a command
    gets them, so a command cannot write before it has migrated what it read.

    Attributes:
        tokens: The token cache.
        active: The active-credential pointer.
        prefs: The per-credential preferences.
    """

    tokens: FileTokenCache
    active: ActiveCredentialFile
    prefs: CredentialPreferencesStore
