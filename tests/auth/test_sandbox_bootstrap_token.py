"""Unit tests for the sandbox bootstrap-token persistence helper.

The bootstrap flow rewrites the bearer cache entry after a successful
PKCE exchange, replacing the bearer pair and the session end over any
existing entry.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

import pytest

from smartbroker_plus_sdk import CachedToken, FileTokenCache, TokenResponse
from tests.sandbox.bootstrap_token import _persist_bootstrap_token

_BASE_URL = "https://api.sand.example.com"
_CLIENT_ID = "sandbox-client"
_CACHE_KEY = f"{_BASE_URL}|{_CLIENT_ID}"
_THIRTY_DAYS = 30 * 24 * 60 * 60
# Clock drift between the exchange and the assertion.
_TOLERANCE = 5


def _fresh_login(refresh_expires_in: Optional[int] = _THIRTY_DAYS) -> TokenResponse:
    return TokenResponse(
        access_token="fresh_access",
        refresh_token="fresh_refresh",
        expires_in=180,
        token_type="Bearer",
        refresh_expires_in=refresh_expires_in,
    )


def _seed_stale(cache: FileTokenCache, refresh_expires_at: Optional[float]) -> None:
    cache.save(
        _CACHE_KEY,
        CachedToken(
            access_token="stale",
            refresh_token="r_stale",
            expires_at=time.time(),
            refresh_expires_at=refresh_expires_at,
            client_secret="prior-secret",
        ),
    )


def _loaded(cache: FileTokenCache) -> CachedToken:
    loaded = cache.load(_CACHE_KEY)
    assert loaded is not None
    return loaded


class TestPersistBootstrapToken:
    def test_creates_entry_when_cache_is_empty(self, tmp_path: Path) -> None:
        cache = FileTokenCache(tmp_path)

        _persist_bootstrap_token(
            cache, _CACHE_KEY, _fresh_login(), client_secret="sandbox-secret"
        )

        loaded = _loaded(cache)
        assert loaded.access_token == "fresh_access"
        assert loaded.refresh_token == "fresh_refresh"
        assert loaded.client_secret == "sandbox-secret"

    def test_replaces_the_bearer_pair_when_entry_exists(self, tmp_path: Path) -> None:
        cache = FileTokenCache(tmp_path)
        _seed_stale(cache, None)

        _persist_bootstrap_token(
            cache, _CACHE_KEY, _fresh_login(), client_secret="sandbox-secret"
        )

        loaded = _loaded(cache)
        assert loaded.access_token == "fresh_access"
        assert loaded.refresh_token == "fresh_refresh"
        assert loaded.client_secret == "sandbox-secret"

    def test_keeps_prior_client_secret_when_caller_omits_one(
        self, tmp_path: Path
    ) -> None:
        cache = FileTokenCache(tmp_path)
        _seed_stale(cache, None)

        _persist_bootstrap_token(cache, _CACHE_KEY, _fresh_login())

        assert _loaded(cache).client_secret == "prior-secret"

    def test_records_the_new_session_end(self, tmp_path: Path) -> None:
        cache = FileTokenCache(tmp_path)

        _persist_bootstrap_token(cache, _CACHE_KEY, _fresh_login())

        assert _loaded(cache).refresh_expires_at == pytest.approx(
            time.time() + _THIRTY_DAYS, abs=_TOLERANCE
        )

    def test_replaces_the_previous_sessions_end(self, tmp_path: Path) -> None:
        cache = FileTokenCache(tmp_path)
        _seed_stale(cache, time.time() - 60)

        _persist_bootstrap_token(cache, _CACHE_KEY, _fresh_login())

        assert _loaded(cache).refresh_expires_at == pytest.approx(
            time.time() + _THIRTY_DAYS, abs=_TOLERANCE
        )

    def test_an_unreported_end_replaces_the_previous_one_with_unknown(
        self, tmp_path: Path
    ) -> None:
        cache = FileTokenCache(tmp_path)
        _seed_stale(cache, time.time() + 60)

        _persist_bootstrap_token(cache, _CACHE_KEY, _fresh_login(None))

        assert _loaded(cache).refresh_expires_at is None
