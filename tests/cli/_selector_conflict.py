"""What a command prints when a selector names another authorization server.

Data commands and the auth commands that act on one credential refuse such a
selector with the same message; the tests of each build the expected text
here, and read the cache directory back to prove a refusal changed nothing.
"""

from __future__ import annotations

from tests._seeding import (
    Seeder,
)

SAND_AUTH_BASE = "https://auth.sand.paas.winning.wocio.de/realms/smartbroker"
PROD_AUTH_BASE = "https://secure.smartbrokerplus.de/realms/smartbroker"


def selector_conflict(credential: str, stored: str, named: str) -> str:
    """The refusal, as the console prints it with its wrapping undone.

    Args:
        credential: The credential's long label, ``alias (client @ base)``.
        stored: The authorization server stored for it.
        named: The server the selectors resolve to.

    Returns:
        The full ``Configuration Error`` line.
    """
    return (
        f"Configuration Error: {credential} was issued by {stored}, but --env /"
        " --auth-base-url (or SMARTBROKER_ENV / SMARTBROKER_AUTH_BASE_URL) name"
        f" {named}. This command would still run as that credential: unset the"
        " selector, or switch credentials with 'sbplus auth use <alias>'."
    )


def cache_files(seed: Seeder) -> dict[str, bytes]:
    """Every file in the CLI cache directory, by name, as stored bytes.

    Token rows, preference rows and the active pointer all live there, so
    two equal snapshots mean a command removed, rewrote and moved nothing.
    """
    return {
        path.name: path.read_bytes()
        for path in sorted(seed.cache_dir.iterdir())
        if path.is_file()
    }
