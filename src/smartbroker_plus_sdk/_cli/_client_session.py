"""The client a command runs with, and the cache row it last saw."""

import dataclasses

from smartbroker_plus_sdk import FileTokenCache
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._prepared_credential import PreparedCredential
from smartbroker_plus_sdk._client import SmartbrokerClient


@dataclasses.dataclass
class ClientSession:
    """One command's authenticated client and the credential it runs as.

    Attributes:
        client: The client the command sends its requests with.
        ctx: The CLI context the client was built from.
        prepared: The prepared credential the client was built from: its
            checked target, token and secret. It is the session's only
            credential material: persistence writes the target's cache row
            with its secret, and automatic re-login takes the target's client
            id and issuer, so the browser and the code exchange use the
            server the client talks to.
        seen_access_token: The access token the session last knew its cache
            row to hold: the one it was seeded from, then each one it wrote.
            A row holding another was written by a concurrent command, such
            as a rotation, and is left alone.
        tokens: The token cache the command opened, which persistence
            writes the row back to.
    """

    client: SmartbrokerClient
    ctx: CliContext
    prepared: PreparedCredential
    seen_access_token: str
    tokens: FileTokenCache
