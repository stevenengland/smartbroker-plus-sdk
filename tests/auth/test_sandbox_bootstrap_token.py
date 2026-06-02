"""Unit tests for the sandbox bootstrap-token persistence helper.

The bootstrap flow rewrites the bearer cache entry after a successful
PKCE exchange. Persistence must preserve any nested ``two_factor`` token
that was attached on a previous run; otherwise the next sandbox
operation has to re-prompt for a push approval.
"""

from __future__ import annotations

import time
from pathlib import Path

from smartbroker_plus_sdk import CachedToken, FileTokenCache
from smartbroker_plus_sdk._auth._token_cache._cached_token import CachedTwoFactorToken
from tests.sandbox.bootstrap_token import _persist_bootstrap_token

_BASE_URL = "https://api.sand.example.com"
_CLIENT_ID = "sandbox-client"
_CACHE_KEY = f"{_BASE_URL}|{_CLIENT_ID}"


class TestPersistBootstrapToken:
    def test_creates_entry_when_cache_is_empty(self, tmp_path: Path) -> None:
        cache = FileTokenCache(tmp_path)

        _persist_bootstrap_token(
            cache,
            _CACHE_KEY,
            access_token="fresh_access",
            refresh_token="fresh_refresh",
            expires_in=3600.0,
            client_secret="sandbox-secret",
        )

        loaded = cache.load(_CACHE_KEY)
        assert loaded is not None
        assert loaded.access_token == "fresh_access"
        assert loaded.refresh_token == "fresh_refresh"
        assert loaded.client_secret == "sandbox-secret"
        assert loaded.two_factor is None

    def test_preserves_nested_two_factor_when_entry_exists(
        self, tmp_path: Path
    ) -> None:
        cache = FileTokenCache(tmp_path)
        two_factor = CachedTwoFactorToken(
            id="tf-456",
            status="APPROVED",
            iat=int(time.time()),
            exp=int(time.time() + 1800),
        )
        cache.save(
            _CACHE_KEY,
            CachedToken(
                access_token="stale",
                refresh_token="r_stale",
                expires_at=time.time(),
                client_secret="prior-secret",
                two_factor=two_factor,
            ),
        )

        _persist_bootstrap_token(
            cache,
            _CACHE_KEY,
            access_token="fresh_access",
            refresh_token="fresh_refresh",
            expires_in=3600.0,
            client_secret="sandbox-secret",
        )

        loaded = cache.load(_CACHE_KEY)
        assert loaded is not None
        assert loaded.access_token == "fresh_access"
        assert loaded.refresh_token == "fresh_refresh"
        assert loaded.client_secret == "sandbox-secret"
        assert loaded.two_factor == two_factor

    def test_keeps_prior_client_secret_when_caller_omits_one(
        self, tmp_path: Path
    ) -> None:
        cache = FileTokenCache(tmp_path)
        cache.save(
            _CACHE_KEY,
            CachedToken(
                access_token="stale",
                refresh_token="r_stale",
                expires_at=time.time(),
                client_secret="prior-secret",
            ),
        )

        _persist_bootstrap_token(
            cache,
            _CACHE_KEY,
            access_token="fresh_access",
            refresh_token="fresh_refresh",
            expires_in=3600.0,
        )

        loaded = cache.load(_CACHE_KEY)
        assert loaded is not None
        assert loaded.client_secret == "prior-secret"
