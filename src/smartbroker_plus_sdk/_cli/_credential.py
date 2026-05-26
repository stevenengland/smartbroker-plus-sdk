"""Credential — data shapes, helpers, and stringifiers for the auth layer.

Replaces the legacy ``account`` vocabulary across CLI and auth code.
``Credential`` and ``CredentialEntry`` are the value objects every
downstream slice depends on; the five helpers (``key_for``,
``validate_alias``, ``derive_alias_from_base_url``, ``display_label``,
``display_long``) provide the canonical operations.
"""

import re
from dataclasses import dataclass
from enum import Enum
from typing import Iterable, Optional
from urllib.parse import urlparse


@dataclass(frozen=True)
class Credential:
    """Resolved credential triple.

    Args:
        base_url: The API base URL the credential authenticates against.
        client_id: The OAuth client identifier.
        alias: Optional user-facing label; the canonical identifier in
            user-visible messages once downstream slices wire it in.
    """

    base_url: str
    client_id: str
    alias: Optional[str] = None


@dataclass
class CredentialEntry:
    """Picker/list record for a cached credential.

    Held in ``_cli/_credential.py`` per addendum F2 so ``_cli/_prompts.py``
    contains only the picker function.
    """

    cache_key: str
    base_url: str
    client_id: str
    alias: Optional[str]
    environment: Optional[str]
    auth_base_override: Optional[str]
    is_active: bool


class ReservedCredential(str, Enum):
    """Reserved alias names mapped to canonical sand/prod base URLs."""

    SAND = "sand"
    PROD = "prod"


RESERVED_BASE_URLS: dict[ReservedCredential, str] = {
    ReservedCredential.SAND: "https://api.sand.paas.winning.wocio.de",
    ReservedCredential.PROD: "https://api.prod.paas.winning.wocio.de",
}

_ALIAS_PATTERN = re.compile(r"^[a-z0-9._\-]{1,32}$")


def key_for(credential: Credential) -> str:
    """Return the on-disk cache key for ``credential``.

    Byte format ``{base_url}|{client_id}`` is locked by PRD #380's on-disk
    shape; alias is intentionally absent from the key.
    """
    return f"{credential.base_url}|{credential.client_id}"


def validate_alias(name: str) -> None:
    """Raise ``ValueError`` if ``name`` is not a valid credential alias.

    Allowed: ``[a-z0-9._-]{1,32}``. Reserved names (``sand``, ``prod``)
    are rejected outright by ``validate_alias`` because reserved aliases
    are tied to their canonical base URLs and cannot be reused as
    user-chosen labels — see addendum F5.
    """
    if not _ALIAS_PATTERN.fullmatch(name):
        raise ValueError(f"Invalid alias: {name!r}")
    if name in {member.value for member in ReservedCredential}:
        raise ValueError(f"Alias {name!r} is reserved")


def derive_alias_from_base_url(base_url: str) -> str:
    """Map ``base_url`` to a credential alias.

    Canonical sand/prod base URLs map to ``"sand"`` / ``"prod"``;
    every other URL falls back to its hostname. Used by the lazy
    migration path that backfills aliases on legacy prefs rows
    (addendum F7).
    """
    for reserved, canonical in RESERVED_BASE_URLS.items():
        if base_url == canonical:
            return reserved.value
    return urlparse(base_url).hostname or base_url


def is_alias_used(alias: str, existing: Iterable[Optional[str]]) -> bool:
    """Return ``True`` iff ``alias`` matches any non-None entry in ``existing``.

    Case-sensitive: ``validate_alias`` already rejects uppercase, so
    cross-case collisions are unreachable in valid input. The caller is
    expected to exclude the row being upserted from ``existing`` when
    re-checking on update.
    """
    return any(alias == known for known in existing if known is not None)


def display_label(entry: CredentialEntry) -> str:
    """Return the short display form: alias, hostname, or cache key.

    Per addendum F1, this is the *picker* form — preserves today's
    one-line picker UX. ``display_long`` returns the canonical user-
    visible form.
    """
    if entry.alias:
        return entry.alias
    if entry.auth_base_override:
        parsed = urlparse(entry.auth_base_override)
        hostname = parsed.hostname or entry.auth_base_override
        if parsed.port and parsed.port not in (80, 443):
            return f"{hostname}:{parsed.port}"
        return hostname
    return entry.cache_key


def display_long(entry: CredentialEntry) -> str:
    """Return the canonical long form ``<alias> (<client-id> @ <base-url>)``.

    The resolver path is expected to derive/auto-fill the alias before
    this call — once the downstream slices land, every user-visible
    auth message routes through this stringifier (per addendum F1).
    """
    return f"{entry.alias} ({entry.client_id} @ {entry.base_url})"
