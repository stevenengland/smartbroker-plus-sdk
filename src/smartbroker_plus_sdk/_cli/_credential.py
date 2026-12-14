"""Credential — data shapes, helpers, and stringifiers for the auth layer.

Replaces the legacy ``account`` vocabulary across CLI and auth code.
``Credential`` and ``CredentialEntry`` are the value objects every
downstream slice depends on; the five helpers (``key_for``,
``validate_alias``, ``derive_alias_from_base_url``, ``display_label``,
``display_long``) provide the canonical operations.
"""

import re
import sys
from dataclasses import dataclass, replace
from enum import Enum
from types import MappingProxyType
from typing import Iterable, Mapping, Optional
from urllib.parse import urlparse, urlsplit, urlunsplit

from smartbroker_plus_sdk._auth._credential_prefs import (
    CredentialPreferences,
)
from smartbroker_plus_sdk._auth._environments import (
    AuthEndpoints,
    Environment,
    resolve_custom_environment,
    resolve_environment,
)
from smartbroker_plus_sdk._auth._token_cache._cached_token import CachedToken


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


@dataclass(frozen=True)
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


RESERVED_BASE_URLS: Mapping[ReservedCredential, str] = MappingProxyType(
    {
        reserved: resolve_environment(Environment(reserved.value)).api_base_url
        for reserved in ReservedCredential
    }
)

_ENVIRONMENTS = frozenset(environment.value for environment in Environment)

ALIAS_MAX_LENGTH = 32
_ALIAS_PATTERN = re.compile(rf"^[a-z0-9._\-]{{1,{ALIAS_MAX_LENGTH}}}$")
_INVALID_URL = "an invalid URL"


def key_for(credential: Credential) -> str:
    """Return the on-disk cache key for ``credential``.

    Byte format ``{base_url}|{client_id}`` is locked by PRD old#380's on-disk
    shape; alias is intentionally absent from the key.
    """
    return f"{credential.base_url}|{credential.client_id}"


def entry_for(
    cache_key: str,
    prefs: Optional[CredentialPreferences],
    active_key: Optional[str],
) -> CredentialEntry:
    """Return the entry for ``cache_key``: the one reader of the key format.

    The key is parsed here and nowhere else, and whether the row is the
    active credential is decided here from ``active_key`` rather than
    patched onto an entry by each caller. A row without a preferences row
    carries no alias and no stored authorization server.

    Args:
        cache_key: A key in the ``key_for`` format.
        prefs: The row's preferences, or ``None`` when none are stored.
        active_key: The active credential's cache key, if any.

    Returns:
        The entry describing the cached row.
    """
    base_url, _, client_id = cache_key.partition("|")
    return CredentialEntry(
        cache_key=cache_key,
        base_url=base_url,
        client_id=client_id,
        alias=None if prefs is None else prefs.alias,
        environment=None if prefs is None else prefs.environment,
        auth_base_override=None if prefs is None else prefs.auth_base_override,
        is_active=cache_key == active_key,
    )


def issuer_preferences(token: CachedToken) -> Optional[CredentialPreferences]:
    """Return the preferences the login that cached ``token`` wrote with it.

    The issuer, environment and alias in a token row were written in the
    same record as the pair, so unlike the preferences file they cannot
    describe another login. A row without an issuer, or whose named
    environment no longer resolves to the issuer it stored, binds nothing.

    Args:
        token: A cached token row.

    Returns:
        The preferences bound to the pair, or ``None`` when the row does not
        bind its issuer.
    """
    if token.issuer is None:
        return None
    if token.environment is not None and not _declares(token.environment, token.issuer):
        return None
    return CredentialPreferences(
        schema_version=1,
        environment=token.environment,
        auth_base_override=None if token.environment else token.issuer,
        alias=token.alias,
    )


def server_named(
    environment: Optional[str], auth_base_override: Optional[str]
) -> Optional[AuthEndpoints]:
    """The server a credential description names.

    Args:
        environment: The named environment it gives, if any.
        auth_base_override: The custom authorization server it gives, if any.

    Returns:
        The server's endpoints, or ``None`` when it names none, or names an
        environment this version lacks.
    """
    if environment:
        try:
            named = Environment(environment)
        except ValueError:
            return None
        return resolve_environment(named)
    if auth_base_override:
        return resolve_custom_environment(auth_base_override)
    return None


def bound_server(token: CachedToken) -> Optional[AuthEndpoints]:
    """The server ``token``'s row binds, by the rule every read applies.

    Args:
        token: A token row.

    Returns:
        The server that issued its pair, or ``None`` when the row binds none.
    """
    bound = issuer_preferences(token)
    if bound is None:
        return None
    return server_named(bound.environment, bound.auth_base_override)


def _declares(environment: str, issuer: str) -> bool:
    """Whether the named ``environment`` still resolves to ``issuer``."""
    try:
        declared = resolve_environment(Environment(environment))
    except ValueError:
        return False
    return declared.auth_url == issuer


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


def next_free_alias(
    base: str,
    taken: Iterable[Optional[str]],
    *,
    max_length: int = sys.maxsize,
) -> str:
    """Return ``base``, or the first free ``base-2``, ``base-3``, … variant.

    The single collision-suffix policy: the first credential to claim a
    name keeps the bare form, later arrivals step aside. Shared by the
    lazy migration that backfills legacy rows and by the login prompt
    that suggests a default, so a suggestion can never land on a name
    the migration has already handed out.

    With ``max_length``, ``base`` is cut so that it, and any suffixed
    variant, fits. The login prompt passes ``ALIAS_MAX_LENGTH`` so its
    suggestion passes ``validate_alias``; the migration passes nothing,
    leaving the names it derives as they have always been.
    """
    claimed = {name for name in taken if name is not None}
    bare = base[:max_length]
    if bare not in claimed:
        return bare
    suffix = 2
    while _suffixed(base, suffix, max_length) in claimed:
        suffix += 1
    return _suffixed(base, suffix, max_length)


def _suffixed(base: str, suffix: int, max_length: int) -> str:
    tail = f"-{suffix}"
    return f"{base[:max(max_length - len(tail), 0)]}{tail}"


def is_alias_used(alias: str, existing: Iterable[Optional[str]]) -> bool:
    """Return ``True`` iff ``alias`` matches any non-None entry in ``existing``.

    Case-sensitive: ``validate_alias`` already rejects uppercase, so
    cross-case collisions are unreachable in valid input. The caller is
    expected to exclude the row being upserted from ``existing`` when
    re-checking on update.
    """
    return any(alias == known for known in existing if known is not None)


def display_label(entry: CredentialEntry) -> str:
    """Return the short display form: the alias, else the cache key.

    Per addendum F1, this is the *picker* form — preserves today's
    one-line picker UX. ``display_long`` returns the canonical user-
    visible form. Every entry built from a preferences row carries an
    alias, because the cache view gives legacy rows theirs on reading.
    """
    return entry.alias or entry.cache_key


def display_long(entry: CredentialEntry) -> str:
    """Return the canonical long form ``<alias> (<client-id> @ <base-url>)``.

    When ``entry.alias`` is ``None`` (caller bypassed the resolver or no
    prefs row exists for the cache key), the alias is derived on the fly
    from the base URL via :func:`derive_alias_from_base_url` so the
    canonical shape is always produced.
    """
    alias = entry.alias or derive_alias_from_base_url(entry.base_url)
    return f"{alias} ({entry.client_id} @ {entry.base_url})"


def display_redacted(entry: CredentialEntry) -> str:
    """Return :func:`display_long` with the base URL cut by :func:`redacted_url`."""
    return display_long(replace(entry, base_url=redacted_url(entry.base_url)))


def redacted_url(url: str) -> str:
    """Scheme, host and path only: userinfo, query and fragment can hold secrets."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return _INVALID_URL
    host = parts.netloc.rpartition("@")[2]
    if not parts.scheme or not host:
        return _INVALID_URL
    return urlunsplit((parts.scheme, host, parts.path, "", ""))


def login_command(entry: CredentialEntry, *, with_new_secret: bool = False) -> str:
    """Return the quoted login that recreates ``entry`` at its own server.

    URLs are shown without userinfo, query or fragment.

    Args:
        entry: The credential to log in again.
        with_new_secret: Whether the login must carry a new client secret,
            which the returned phrase then says.

    Returns:
        The command in single quotes, as recovery messages show it.
    """
    if entry.environment in _ENVIRONMENTS:
        command = f"sbplus auth login --env {entry.environment}"
    elif entry.auth_base_override:
        server = redacted_url(entry.auth_base_override)
        command = f"sbplus --auth-base-url {server} auth login"
    else:
        # No server this version knows: the login names the key and asks
        # for the environment.
        base_url = redacted_url(entry.base_url)
        command = (
            f"sbplus --base-url {base_url} --client-id {entry.client_id} auth login"
        )
    if with_new_secret:
        return f"'{command}' with the new secret"
    return f"'{command}'"


class AliasResolutionError(LookupError):
    """An alias does not resolve to a cached credential."""


class UnknownAliasError(AliasResolutionError):
    """No cached credential carries the requested alias."""


class ReservedAliasUncachedError(AliasResolutionError):
    """A reserved alias resolves to a canonical base URL with no cached row."""


def resolve_alias(alias: str, entries: Iterable[CredentialEntry]) -> CredentialEntry:
    """Resolve ``alias`` to one of ``entries``, taken in order.

    Reserved aliases (``sand``, ``prod``) name the first entry at the
    canonical base URL; on miss ``ReservedAliasUncachedError`` is raised
    carrying the canonical URL. Any other alias names the first entry that
    carries it. A legacy row carries the alias the migration gives it, as
    every ``CacheView`` holds it.

    Args:
        alias: User-typed alias from ``sbplus auth use <alias>``.
        entries: The credentials to search, consumed only up to the match.

    Returns:
        The matching entry.

    Raises:
        ReservedAliasUncachedError: ``alias`` is a member of
            ``ReservedCredential`` but no entry has the canonical base URL.
            Message embeds the canonical URL so the CLI layer can surface it
            verbatim.
        UnknownAliasError: ``alias`` is not reserved and no entry carries it.
    """
    reserved_canonical = {
        member.value: RESERVED_BASE_URLS[member] for member in ReservedCredential
    }
    canonical = reserved_canonical.get(alias)
    if canonical is not None:
        for entry in entries:
            if entry.base_url == canonical:
                return entry
        raise ReservedAliasUncachedError(
            f"Reserved alias {alias!r} resolves to {canonical} "
            "but no matching credential is cached. "
            f"Run 'sbplus auth login --env {alias}' first."
        )

    for entry in entries:
        if entry.alias is not None and entry.alias == alias:
            return entry

    raise UnknownAliasError(
        f"No credential aliased {alias!r}. "
        "Run 'sbplus auth list' to see available aliases."
    )
