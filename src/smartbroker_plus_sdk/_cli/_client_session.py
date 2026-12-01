"""The client a command runs with, and the cache row it last saw."""

import dataclasses

from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._credential import Credential
from smartbroker_plus_sdk._client import SmartbrokerClient


@dataclasses.dataclass
class ClientSession:
    """One command's authenticated client and the credential it runs as.

    Attributes:
        client: The client the command sends its requests with.
        ctx: The CLI context the client was built from.
        credential: The credential whose cache row the session writes.
        seen_access_token: The access token the session last knew its cache
            row to hold: the one it was seeded from, then each one it wrote.
            A row holding another was written by a concurrent command, such
            as a rotation, and is left alone.
    """

    client: SmartbrokerClient
    ctx: CliContext
    credential: Credential
    seen_access_token: str
