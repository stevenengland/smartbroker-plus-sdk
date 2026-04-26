"""E2E helpers: token-cache seeder and SmartbrokerClient builder."""

from __future__ import annotations

import time
from pathlib import Path

from smartbroker_plus_sdk import CachedToken, FileTokenCache, SmartbrokerClient

_TOKEN_URL_SUFFIX = "/protocol/openid-connect/token"
_FAKE_CLIENT_ID = "e2e-client"


def seed_token_cache(cache_dir: Path, base_url: str, token: str) -> None:
    """Write a non-expired token into FileTokenCache so the CLI skips auth.

    Args:
        cache_dir: Directory used by FileTokenCache.
        base_url: API base URL (used as part of the cache key).
        token: Fake access/refresh token string to seed.
    """
    cache = FileTokenCache(cache_dir)
    key = f"{base_url}|{_FAKE_CLIENT_ID}"
    cached = CachedToken(
        access_token=token,
        refresh_token=token,
        expires_at=time.time() + 3600,
    )
    cache.save(key, cached)


def build_client(base_url: str, token: str) -> SmartbrokerClient:
    """Build a SmartbrokerClient pointed at WireMock with a seeded token.

    Args:
        base_url: WireMock container base URL.
        token: Fake bearer token to seed into the OAuth layer.

    Returns:
        A ready SmartbrokerClient that will not attempt a real OAuth flow.
    """
    client = SmartbrokerClient(
        base_url=base_url,
        token_url=f"{base_url}{_TOKEN_URL_SUFFIX}",
        api_key="e2e-api-key",
        client_id=_FAKE_CLIENT_ID,
        client_secret="e2e-secret",
    )
    client._oauth.seed_tokens(
        access_token=token,
        refresh_token=token,
        expires_in=3600,
    )
    return client
