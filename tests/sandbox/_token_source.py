"""Resolve sandbox-test OAuth tokens from env vars or the unified CLI cache.

Sandbox tests share the same on-disk token store as ``sbplus auth login``;
this module owns the cascade: ``SB_SANDBOX_ACCESS_TOKEN`` /
``SB_SANDBOX_REFRESH_TOKEN`` env vars first (CI-friendly), then the
``FileTokenCache`` directory resolved by the SDK's path resolver, then a
miss signal.
"""

from __future__ import annotations

import dataclasses
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping, Optional

from smartbroker_plus_sdk import CachedToken, FileTokenCache
from smartbroker_plus_sdk._auth._token_cache._path_resolver import resolve_cache_dir

REFRESH_SKEW_SECONDS = 30
_ENV_ACCESS_TOKEN = "SB_SANDBOX_ACCESS_TOKEN"
_ENV_REFRESH_TOKEN = "SB_SANDBOX_REFRESH_TOKEN"
_ENV_TOKEN_TTL_SECONDS = 3600.0


@dataclass(frozen=True)
class SandboxTokenSource:
    """Loaded sandbox tokens plus the cache backing them, if any.

    Attributes:
        cached: The token pair seeded into the client.
        cache: The ``FileTokenCache`` the tokens came from, or ``None``
            when sourced from environment variables.
        cache_key: The key used to load from ``cache``; ``None`` for the
            env path.
    """

    cached: CachedToken
    cache: Optional[FileTokenCache]
    cache_key: Optional[str]


def load_sandbox_tokens(
    base_url: str,
    client_id: str,
    env: Optional[Mapping[str, str]] = None,
    cache_dir: Optional[Path] = None,
) -> Optional[SandboxTokenSource]:
    """Resolve sandbox tokens via env-vars then the CLI file cache.

    Args:
        base_url: Sandbox API base URL; used to build the cache key.
        client_id: OAuth2 client ID; used to build the cache key.
        env: Environment mapping to consult; defaults to ``os.environ``.
        cache_dir: Override directory for the file cache; defaults to
            ``resolve_cache_dir()`` (the same path the CLI writes to).

    Returns:
        A ``SandboxTokenSource`` when tokens are available, else
        ``None``.
    """
    env_map = os.environ if env is None else env
    access = env_map.get(_ENV_ACCESS_TOKEN, "")
    refresh = env_map.get(_ENV_REFRESH_TOKEN, "")
    if access and refresh:
        env_cached = CachedToken(
            access_token=access,
            refresh_token=refresh,
            expires_at=time.time() + _ENV_TOKEN_TTL_SECONDS,
        )
        return SandboxTokenSource(cached=env_cached, cache=None, cache_key=None)

    target_dir = resolve_cache_dir() if cache_dir is None else cache_dir
    cache = FileTokenCache(target_dir)
    cache_key = f"{base_url}|{client_id}"
    file_cached = cache.load(cache_key)
    if file_cached is None:
        return None
    return SandboxTokenSource(cached=file_cached, cache=cache, cache_key=cache_key)


def persist_refreshed(
    source: SandboxTokenSource,
    access_token: str,
    refresh_token: str,
    expires_in: float,
) -> None:
    """Write a refreshed token pair back to the source cache.

    No-op when the source is the env-var path (``source.cache`` is
    ``None``); env-sourced tokens stay in-process.

    Args:
        source: The original token source returned by
            :func:`load_sandbox_tokens`.
        access_token: The freshly minted access token.
        refresh_token: The refresh token to persist alongside.
        expires_in: Seconds until ``access_token`` expires.
    """
    if source.cache is None or source.cache_key is None:
        return
    refreshed = dataclasses.replace(
        source.cached,
        access_token=access_token,
        refresh_token=refresh_token,
        expires_at=time.time() + expires_in,
    )
    source.cache.save(source.cache_key, refreshed)
