"""E2E support helpers.

The e2e ring drives the installed ``sbplus`` console script via
subprocess (see ``tests/e2e/conftest.py:cli_runner``), so it needs the
CLI's on-disk token cache pre-seeded — the subprocess cannot share an
in-memory client. ``seed_token_cache`` is the canonical way to skip the
browser auth flow inside an e2e test.

``FAKE_CLIENT_ID`` is the OAuth client identifier shared by the cache
key (``f"{base_url}|{FAKE_CLIENT_ID}"``) and the ``SMARTBROKER_CLIENT_ID``
env var the ``cli_runner`` fixture exports — keep the two in sync.
"""

from __future__ import annotations

import time
from pathlib import Path

from smartbroker_plus_sdk import (
    ActiveCredential,
    ActiveCredentialStore,
    CachedToken,
    FileTokenCache,
)

FAKE_CLIENT_ID = "e2e-client"


def seed_active_credential(
    cache_dir: Path,
    base_url: str,
    client_id: str = FAKE_CLIENT_ID,
) -> None:
    """Write an active credential pointer so the CLI credential gate passes."""
    store = ActiveCredentialStore(cache_dir)
    store.save(ActiveCredential(base_url=base_url, client_id=client_id))


def seed_token_cache(
    cache_dir: Path,
    base_url: str,
    token: str,
    *,
    ttl_seconds: float = 3600.0,
) -> None:
    """Write a token into FileTokenCache so the CLI skips the browser flow.

    Args:
        cache_dir: Directory used by FileTokenCache.
        base_url: API base URL (used as part of the cache key).
        token: Fake access/refresh token string to seed.
        ttl_seconds: Seconds-until-expiry. Pass a negative value to seed
            an already-expired token (used by the auto-relogin e2e flow
            to force the CLI to attempt a refresh).
    """
    cache = FileTokenCache(cache_dir)
    key = f"{base_url}|{FAKE_CLIENT_ID}"
    cached = CachedToken(
        access_token=token,
        refresh_token=token,
        expires_at=time.time() + ttl_seconds,
    )
    cache.save(key, cached)
