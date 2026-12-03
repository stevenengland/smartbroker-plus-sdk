"""Seed the CLI's on-disk credential state through the SDK's public surface.

The CLI reads three files from its cache directory: the token cache
(``FileTokenCache``), the active-credential pointer
(``ActiveCredentialStore``) and the per-credential preferences
(``credential_prefs.json``). The first two are public API and are written
through it. The preferences store is internal, so :class:`Seeder` writes the
file in its persisted on-disk shape instead; the contract test
``tests/cli/test_cli_seeded_prefs_contract.py`` holds that shape to what a
real ``sbplus auth login`` writes.

The e2e ring drives the installed console script in a subprocess and seeds
the same files through the same :class:`Seeder`.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Optional
from urllib.parse import urlparse

from smartbroker_plus_sdk import (
    ActiveCredential,
    ActiveCredentialStore,
    AuthEndpoints,
    CachedToken,
    Environment,
    FileTokenCache,
    resolve_custom_environment,
    resolve_environment,
)
from tests._token_state import (
    FRESH,
    TokenState,
)

CLIENT_ID = "test-client"
"""The client id every :class:`Seeder` constructor uses unless told otherwise."""

CLIENT_SECRET = "test-client-secret"  # pragma: allowlist secret
"""The client secret every :class:`Seeder` constructor caches unless told otherwise."""

PREFS_FILENAME = "credential_prefs.json"
_DIR_MODE = 0o700
_FILE_MODE = 0o600

NamedEnv = Literal["sand", "prod"]


def api_base_of(env: NamedEnv) -> str:
    """The API base URL a named environment resolves to.

    Args:
        env: ``"sand"`` or ``"prod"``.

    Returns:
        The environment's API base URL.
    """
    return resolve_environment(Environment(env)).api_base_url


@dataclass(frozen=True)
class SeededCredential:
    """What a :class:`Seeder` constructor wrote, for assertions.

    Attributes:
        key: The cache key, ``"<base_url>|<client_id>"``.
        base_url: The API base URL the credential talks to.
        client_id: The OAuth client id.
        alias: The preferences alias, or ``None`` without a prefs row.
        environment: ``"sand"``/``"prod"`` for a named-environment row,
            otherwise ``None``.
        auth_base_url: The custom authorization server, or ``None``.
        endpoints: The authorization server the prefs row points at, or
            ``None`` when no row was written.
        access_token: The cached access token.
        refresh_token: The cached refresh token.
        client_secret: The cached client secret, or ``None``.
    """

    key: str
    base_url: str
    client_id: str
    alias: Optional[str]
    environment: Optional[str]
    auth_base_url: Optional[str]
    endpoints: Optional[AuthEndpoints]
    access_token: str
    refresh_token: str
    client_secret: Optional[str]


def cache_key(base_url: str, client_id: str) -> str:
    """The token-cache key of a credential.

    Args:
        base_url: The API base URL.
        client_id: The OAuth client id.

    Returns:
        ``"<base_url>|<client_id>"``.
    """
    return f"{base_url}|{client_id}"


class Seeder:
    """Writes credentials into one CLI cache directory.

    One constructor per kind of credential, so a test says which it seeds:
    :meth:`credential` (a named environment, as ``sbplus auth login``
    leaves it), :meth:`custom_server` (a custom authorization server) and
    :meth:`without_prefs` (a cached pair whose authorization server is
    unknown, because no preferences row exists). The first two cache the
    pair bound to its issuer unless ``legacy`` asks for the shape an
    earlier release left, whose issuer only the preferences row names.

    Args:
        cache_dir: The directory ``SMARTBROKER_CACHE_DIR`` points at.
    """

    def __init__(self, cache_dir: Path) -> None:
        self.cache_dir = cache_dir

    def credential(
        self,
        env: NamedEnv = "sand",
        *,
        base_url: Optional[str] = None,
        client_id: str = CLIENT_ID,
        alias: Optional[str] = None,
        active: bool = True,
        token: TokenState = FRESH,
        client_secret: Optional[str] = CLIENT_SECRET,
        access_token: Optional[str] = None,
        refresh_token: Optional[str] = None,
        legacy: bool = False,
    ) -> SeededCredential:
        """Seed a named-environment credential, as ``sbplus auth login`` leaves it.

        Args:
            env: ``"sand"`` or ``"prod"``.
            base_url: The API base URL; defaults to the environment's.
            client_id: The OAuth client id.
            alias: The prefs alias; defaults to the environment name.
            active: Point the active-credential store at this credential.
            token: :data:`FRESH`, :data:`EXPIRED` or
                :func:`session_ending_in`.
            client_secret: Secret to cache with the pair; ``None`` caches none.
            access_token: Defaults to ``"access-<alias>"``.
            refresh_token: Defaults to ``"refresh-<alias>"``.
            legacy: Cache the pair as an earlier release did, without the
                issuer that minted it; only the preferences row names it.

        Returns:
            What was written.
        """
        endpoints = resolve_environment(Environment(env))
        chosen_alias = alias or env
        seeded = self._seed(
            SeededCredential(
                key=cache_key(base_url or endpoints.api_base_url, client_id),
                base_url=base_url or endpoints.api_base_url,
                client_id=client_id,
                alias=chosen_alias,
                environment=env,
                auth_base_url=None,
                endpoints=endpoints,
                access_token=access_token or f"access-{chosen_alias}",
                refresh_token=refresh_token or f"refresh-{chosen_alias}",
                client_secret=client_secret,
            ),
            token,
            active,
            bound=not legacy,
        )
        self.prefs_row(seeded.key, env, None, chosen_alias)
        return seeded

    def custom_server(
        self,
        auth_base_url: str,
        *,
        base_url: str,
        client_id: str = CLIENT_ID,
        alias: Optional[str] = None,
        active: bool = True,
        token: TokenState = FRESH,
        client_secret: Optional[str] = CLIENT_SECRET,
        access_token: Optional[str] = None,
        refresh_token: Optional[str] = None,
        legacy: bool = False,
    ) -> SeededCredential:
        """Seed a credential against a custom authorization server.

        Args:
            auth_base_url: The authorization server, ending in
                ``/realms/<realm>``.
            base_url: The API base URL.
            client_id: The OAuth client id.
            alias: The prefs alias; defaults to the server's hostname.
            active: Point the active-credential store at this credential.
            token: The token state, as for :meth:`credential`.
            client_secret: Secret to cache with the pair; ``None`` caches none.
            access_token: Defaults to ``"access-<alias>"``.
            refresh_token: Defaults to ``"refresh-<alias>"``.
            legacy: Cache the pair without its issuer, as for
                :meth:`credential`.

        Returns:
            What was written.
        """
        chosen_alias = alias or urlparse(auth_base_url).hostname or client_id
        seeded = self._seed(
            SeededCredential(
                key=cache_key(base_url, client_id),
                base_url=base_url,
                client_id=client_id,
                alias=chosen_alias,
                environment=None,
                auth_base_url=auth_base_url,
                endpoints=resolve_custom_environment(auth_base_url),
                access_token=access_token or f"access-{chosen_alias}",
                refresh_token=refresh_token or f"refresh-{chosen_alias}",
                client_secret=client_secret,
            ),
            token,
            active,
            bound=not legacy,
        )
        self.prefs_row(seeded.key, None, auth_base_url, chosen_alias)
        return seeded

    def without_prefs(
        self,
        base_url: str,
        *,
        client_id: str = CLIENT_ID,
        active: bool = True,
        token: TokenState = FRESH,
        client_secret: Optional[str] = CLIENT_SECRET,
        access_token: Optional[str] = None,
        refresh_token: Optional[str] = None,
    ) -> SeededCredential:
        """Seed a cached pair with no preferences row: its server is unknown.

        Args:
            base_url: The API base URL.
            client_id: The OAuth client id.
            active: Point the active-credential store at this credential.
            token: The token state, as for :meth:`credential`.
            client_secret: Secret to cache with the pair; ``None`` caches none.
            access_token: Defaults to ``"access-<client_id>"``.
            refresh_token: Defaults to ``"refresh-<client_id>"``.

        Returns:
            What was written.
        """
        return self._seed(
            SeededCredential(
                key=cache_key(base_url, client_id),
                base_url=base_url,
                client_id=client_id,
                alias=None,
                environment=None,
                auth_base_url=None,
                endpoints=None,
                access_token=access_token or f"access-{client_id}",
                refresh_token=refresh_token or f"refresh-{client_id}",
                client_secret=client_secret,
            ),
            token,
            active,
        )

    def activate(self, credential: SeededCredential) -> None:
        """Point the active-credential store at ``credential``."""
        ActiveCredentialStore(self.cache_dir).save(
            ActiveCredential(
                base_url=credential.base_url, client_id=credential.client_id
            )
        )

    def prefs_row(
        self,
        key: str,
        env: Optional[str],
        auth_base_url: Optional[str],
        alias: Optional[str],
    ) -> None:
        """Add or replace one row of ``credential_prefs.json``.

        Writes the store's persisted shape: one object per cache key with
        ``schema_version``, ``environment``, ``auth_base_override`` and
        ``alias``. ``alias=None`` writes a legacy row, which the CLI
        migrates (and announces on stderr) on first read.
        """
        rows = self.stored_prefs()
        rows[key] = {
            "schema_version": 1,
            "environment": env,
            "auth_base_override": None if env else auth_base_url,
            "alias": alias,
        }
        self.cache_dir.mkdir(parents=True, exist_ok=True, mode=_DIR_MODE)
        path = self.cache_dir / PREFS_FILENAME
        path.write_text(json.dumps(rows, indent=2), encoding="utf-8")
        os.chmod(path, _FILE_MODE)

    def stored_prefs(self) -> dict[str, dict[str, object]]:
        """The decoded ``credential_prefs.json``, empty when there is none."""
        path = self.cache_dir / PREFS_FILENAME
        if not path.exists():
            return {}
        loaded: dict[str, dict[str, object]] = json.loads(
            path.read_text(encoding="utf-8")
        )
        return loaded

    def token(self, credential: SeededCredential) -> Optional[CachedToken]:
        """The pair the cache now holds for ``credential``, if any."""
        return FileTokenCache(self.cache_dir).load(credential.key)

    def active(self) -> Optional[ActiveCredential]:
        """The credential the active-credential store points at, if any."""
        return ActiveCredentialStore(self.cache_dir).load()

    def cached_keys(self) -> list[str]:
        """Every key the token cache holds."""
        return FileTokenCache(self.cache_dir).keys()

    def _seed(
        self,
        seeded: SeededCredential,
        state: TokenState,
        active: bool,
        *,
        bound: bool = False,
    ) -> SeededCredential:
        now = time.time()
        session_end = state.session_ends_in
        issuer = seeded.endpoints.auth_url if seeded.endpoints and bound else None
        FileTokenCache(self.cache_dir).save(
            seeded.key,
            CachedToken(
                access_token=seeded.access_token,
                refresh_token=seeded.refresh_token,
                expires_at=now + state.expires_in,
                refresh_expires_at=None if session_end is None else now + session_end,
                client_secret=seeded.client_secret,
                issuer=issuer,
                environment=seeded.environment if issuer else None,
                alias=seeded.alias if issuer else None,
            ),
        )
        if active:
            self.activate(seeded)
        return seeded
