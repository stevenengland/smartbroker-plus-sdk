"""Unit tests for the sandbox token-source cascade helper.

Covers env-var precedence over the unified CLI cache, miss handling,
near-expiry detection, and write-back of refreshed tokens.
"""

from __future__ import annotations

import time
from pathlib import Path

from smartbroker_plus_sdk import CachedToken, FileTokenCache
from smartbroker_plus_sdk._auth._token_cache._cached_token import CachedTwoFactorToken
from tests.sandbox._token_source import (
    REFRESH_SKEW_SECONDS,
    SandboxTokenSource,
    load_sandbox_tokens,
    persist_refreshed,
)

_BASE_URL = "https://api.sand.example.com"
_CLIENT_ID = "sandbox-client"
_CACHE_KEY = f"{_BASE_URL}|{_CLIENT_ID}"


class TestLoadSandboxTokens:
    def test_env_vars_take_precedence_over_cache(self, tmp_path: Path) -> None:
        FileTokenCache(tmp_path).save(
            _CACHE_KEY,
            CachedToken(
                access_token="from_cache",
                refresh_token="r_cache",
                expires_at=time.time() + 3600,
            ),
        )
        env = {
            "SB_SANDBOX_ACCESS_TOKEN": "from_env",
            "SB_SANDBOX_REFRESH_TOKEN": "r_env",
        }

        source = load_sandbox_tokens(
            _BASE_URL,
            _CLIENT_ID,
            env=env,
            cache_dir=tmp_path,
        )

        assert source is not None
        assert source.cached.access_token == "from_env"
        assert source.cached.refresh_token == "r_env"
        assert source.cache is None
        assert source.cache_key is None

    def test_falls_back_to_file_cache_when_env_absent(self, tmp_path: Path) -> None:
        cache = FileTokenCache(tmp_path)
        cache.save(
            _CACHE_KEY,
            CachedToken(
                access_token="from_cache",
                refresh_token="r_cache",
                expires_at=time.time() + 3600,
            ),
        )

        source = load_sandbox_tokens(
            _BASE_URL,
            _CLIENT_ID,
            env={},
            cache_dir=tmp_path,
        )

        assert source is not None
        assert source.cached.access_token == "from_cache"
        assert source.cache is not None
        assert source.cache_key == _CACHE_KEY

    def test_env_requires_both_access_and_refresh(self, tmp_path: Path) -> None:
        env = {"SB_SANDBOX_ACCESS_TOKEN": "only_access"}

        source = load_sandbox_tokens(
            _BASE_URL,
            _CLIENT_ID,
            env=env,
            cache_dir=tmp_path,
        )

        assert source is None

    def test_returns_none_when_no_env_and_cache_empty(self, tmp_path: Path) -> None:
        source = load_sandbox_tokens(
            _BASE_URL,
            _CLIENT_ID,
            env={},
            cache_dir=tmp_path,
        )

        assert source is None

    def test_cache_key_uses_base_url_and_client_id(self, tmp_path: Path) -> None:
        cache = FileTokenCache(tmp_path)
        cache.save(
            "https://other.example.com|other-id",
            CachedToken(
                access_token="other",
                refresh_token="other_r",
                expires_at=time.time() + 3600,
            ),
        )

        source = load_sandbox_tokens(
            _BASE_URL,
            _CLIENT_ID,
            env={},
            cache_dir=tmp_path,
        )

        assert source is None


class TestRefreshSkew:
    def test_skew_is_a_positive_number(self) -> None:
        assert REFRESH_SKEW_SECONDS > 0

    def test_cached_token_is_expired_uses_skew_window(self) -> None:
        within_skew = CachedToken(
            access_token="a",
            refresh_token="r",
            expires_at=time.time() + REFRESH_SKEW_SECONDS - 1,
        )
        far_future = CachedToken(
            access_token="a",
            refresh_token="r",
            expires_at=time.time() + REFRESH_SKEW_SECONDS + 600,
        )

        assert within_skew.is_expired(safety_margin=REFRESH_SKEW_SECONDS) is True
        assert far_future.is_expired(safety_margin=REFRESH_SKEW_SECONDS) is False


class TestPersistRefreshed:
    def test_writes_new_token_back_to_cache(self, tmp_path: Path) -> None:
        cache = FileTokenCache(tmp_path)
        source = SandboxTokenSource(
            cached=CachedToken(
                access_token="old",
                refresh_token="r_old",
                expires_at=time.time(),
            ),
            cache=cache,
            cache_key=_CACHE_KEY,
        )

        persist_refreshed(source, "new_access", "new_refresh", expires_in=3600.0)

        loaded = cache.load(_CACHE_KEY)
        assert loaded is not None
        assert loaded.access_token == "new_access"
        assert loaded.refresh_token == "new_refresh"
        assert loaded.expires_at > time.time() + 3000

    def test_no_op_when_cache_is_none(self) -> None:
        source = SandboxTokenSource(
            cached=CachedToken(
                access_token="env_access",
                refresh_token="env_refresh",
                expires_at=time.time() + 3600,
            ),
            cache=None,
            cache_key=None,
        )

        persist_refreshed(source, "ignored", "ignored", expires_in=3600.0)

    def test_preserves_nested_two_factor_when_refreshing_bearer(
        self, tmp_path: Path
    ) -> None:
        cache = FileTokenCache(tmp_path)
        two_factor = CachedTwoFactorToken(
            id="tf-123",
            status="APPROVED",
            iat=int(time.time()),
            exp=int(time.time() + 1800),
        )
        seeded = CachedToken(
            access_token="old",
            refresh_token="r_old",
            expires_at=time.time(),
            two_factor=two_factor,
        )
        cache.save(_CACHE_KEY, seeded)
        source = SandboxTokenSource(
            cached=seeded,
            cache=cache,
            cache_key=_CACHE_KEY,
        )

        persist_refreshed(source, "new_access", "new_refresh", expires_in=3600.0)

        loaded = cache.load(_CACHE_KEY)
        assert loaded is not None
        assert loaded.access_token == "new_access"
        assert loaded.refresh_token == "new_refresh"
        assert loaded.two_factor == two_factor
