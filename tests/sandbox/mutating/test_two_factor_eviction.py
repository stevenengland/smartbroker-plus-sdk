"""Unit tests for the 401-eviction → re-mint contract in the mutating tier.

The sandbox conftest installs a static ``lambda _bearer: token_id`` as the
2FA source.  When a mutating endpoint returns 401 (indicating the token
expired mid-suite), the recovery path is:

  1. Call ``evict_two_factor_from_cache`` to clear the stale entry.
  2. Call ``load_sandbox_two_factor_token`` again to obtain a fresh token.

These tests verify that step 2 correctly reaches the mint branch after
step 1 has cleared the cache, so callers can trust the cascade to
re-mint rather than silently replaying the expired token ID.

The token service is stubbed, so the mint branch never waits on a real
device; ``interactive=True`` is passed explicitly to say so rather than
letting the terminal probe decide.
"""

from __future__ import annotations

import time
from pathlib import Path

from mockito import mock, verify, when

from smartbroker_plus_sdk import FileTokenCache
from smartbroker_plus_sdk import CachedToken
from smartbroker_plus_sdk._auth._token_cache._cached_token import CachedTwoFactorToken
from smartbroker_plus_sdk import TwoFactorClient
from smartbroker_plus_sdk._auth._two_factor_token_source import (
    evict_two_factor_from_cache,
)
from smartbroker_plus_sdk import Token, TokenStatus
from .._two_factor_source import load_sandbox_two_factor_token

_CACHE_KEY = "https://api.sand.example|client-id"


def _seed_bearer_with_two_factor(
    cache: FileTokenCache,
    two_factor: CachedTwoFactorToken,
) -> None:
    cache.save(
        _CACHE_KEY,
        CachedToken(
            access_token="bearer",
            refresh_token="refresh",
            expires_at=time.time() + 3600,
            two_factor=two_factor,
        ),
    )


def test_eviction_causes_remint_on_next_load(tmp_path: Path) -> None:
    """After evicting the cached 2FA token, the next load re-mints rather than replaying the stale ID."""
    cache = FileTokenCache(tmp_path)
    approved = CachedTwoFactorToken(
        id="stale-id",
        status=TokenStatus.APPROVED.value,
        iat=int(time.time() - 60),
        exp=int(time.time() + 1800),
    )
    _seed_bearer_with_two_factor(cache, approved)

    bearer = cache.load(_CACHE_KEY)
    assert bearer is not None
    evict_two_factor_from_cache(cache, _CACHE_KEY, bearer)

    pending_token = Token(
        id="fresh-id",
        status=TokenStatus.PENDING,
        iat=int(time.time()),
        exp=int(time.time() + 1800),
    )
    tfa_client = mock(TwoFactorClient)
    when(tfa_client).create_token("bearer").thenReturn(pending_token)
    when(tfa_client).get_token_status("fresh-id", "bearer").thenReturn(
        TokenStatus.APPROVED
    )

    token_id = load_sandbox_two_factor_token(
        cache=cache,
        mint_kwargs={"client": tfa_client, "bearer_token": "bearer"},
        env={},
        cache_key=_CACHE_KEY,
        interactive=True,
    )

    assert token_id == "fresh-id"
    verify(tfa_client, times=1).create_token("bearer")
