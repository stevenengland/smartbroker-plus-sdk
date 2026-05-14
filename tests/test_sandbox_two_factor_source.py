"""Unit tests for the sandbox 2FA token-source cascade helper.

Covers the pure decision function, env-var precedence, file-cache
read-through, refresh-before-expiry, and cache-eviction semantics.
The cascade tests run against a real :class:`FileTokenCache` and stub
the :class:`TwoFactorClient` boundary with mockito — no private helper
is patched.
"""

from __future__ import annotations

import time
from pathlib import Path

import pytest
from mockito import mock, unstub, verify, when

from smartbroker_plus_sdk import FileTokenCache
from smartbroker_plus_sdk._auth._token_cache._cached_token import (
    CachedToken,
    CachedTwoFactorToken,
)
from smartbroker_plus_sdk._auth._two_factor import TwoFactorClient
from smartbroker_plus_sdk._models._auth import Token, TokenStatus
from tests.sandbox._two_factor_source import (
    _MINT,
    _REFRESH,
    _USE_CACHED,
    SandboxTwoFactorSource,
    _decide_action,
    load_sandbox_two_factor_token,
)


def test_decide_action_returns_use_cached_above_threshold() -> None:
    now = 1_000_000.0
    cached = CachedTwoFactorToken(
        id="abc",
        status=TokenStatus.APPROVED.value,
        iat=int(now - 60),
        exp=int(now + 600),
    )
    assert _decide_action(cached, now) == _USE_CACHED


def test_decide_action_returns_refresh_within_threshold() -> None:
    now = 1_000_000.0
    cached = CachedTwoFactorToken(
        id="abc",
        status=TokenStatus.APPROVED.value,
        iat=int(now - 60),
        exp=int(now + 240),
    )
    assert _decide_action(cached, now) == _REFRESH


def test_decide_action_returns_mint_when_cached_missing_or_pending() -> None:
    now = 1_000_000.0
    assert _decide_action(None, now) == _MINT
    pending = CachedTwoFactorToken(
        id="abc",
        status=TokenStatus.PENDING.value,
        iat=int(now - 60),
        exp=int(now + 9999),
    )
    assert _decide_action(pending, now) == _MINT


_CACHE_KEY = "https://api.example|client-id"


def _seed_bearer_with_two_factor(
    cache: FileTokenCache,
    two_factor: CachedTwoFactorToken,
) -> None:
    """Persist a bearer entry whose nested 2FA token is ``two_factor``."""
    bearer = CachedToken(
        access_token="bearer",
        refresh_token="refresh",
        expires_at=time.time() + 3600,
        two_factor=two_factor,
    )
    cache.save(_CACHE_KEY, bearer)


def _load(
    cache: FileTokenCache,
    tfa_client: TwoFactorClient,
    interactive: bool = True,
) -> SandboxTwoFactorSource:
    """Invoke the cascade with the canonical bearer/cache-key wiring."""
    return load_sandbox_two_factor_token(
        cache=cache,
        mint_kwargs={"client": tfa_client, "bearer_token": "bearer"},
        env={},
        cache_key=_CACHE_KEY,
        interactive=interactive,
    )


def _persisted_two_factor(cache: FileTokenCache) -> CachedTwoFactorToken:
    """Return the nested ``two_factor`` snapshot, failing the test if absent."""
    bearer = cache.load(_CACHE_KEY)
    assert bearer is not None and bearer.two_factor is not None
    return bearer.two_factor


def test_load_returns_cached_when_above_threshold(tmp_path: Path) -> None:
    """Cached 2FA above the safety window is returned verbatim with no
    calls to the ``TwoFactorClient``."""
    try:
        cache = FileTokenCache(tmp_path)
        _seed_bearer_with_two_factor(
            cache,
            CachedTwoFactorToken(
                id="abc",
                status=TokenStatus.APPROVED.value,
                iat=int(time.time() - 60),
                exp=int(time.time() + 600),
            ),
        )
        tfa_client = mock(TwoFactorClient)

        loaded = _load(cache, tfa_client)

        assert loaded.cached.id == "abc"
        assert loaded.cache is cache
        verify(tfa_client, times=0).refresh_token(...)
        verify(tfa_client, times=0).acquire_approved_token(...)
    finally:
        unstub()


def test_load_refreshes_within_threshold_and_persists(tmp_path: Path) -> None:
    """Cached 2FA inside the safety window triggers ``refresh_token``;
    the refreshed snapshot is persisted back onto the bearer entry."""
    try:
        cache = FileTokenCache(tmp_path)
        _seed_bearer_with_two_factor(
            cache,
            CachedTwoFactorToken(
                id="abc",
                status=TokenStatus.APPROVED.value,
                iat=int(time.time() - 60),
                exp=int(time.time() + 60),
            ),
        )
        refreshed_token = Token(
            id="abc",
            status=TokenStatus.APPROVED,
            iat=int(time.time()),
            exp=int(time.time() + 1800),
        )
        tfa_client = mock(TwoFactorClient)
        when(tfa_client).refresh_token("abc", "bearer").thenReturn(refreshed_token)

        loaded = _load(cache, tfa_client)

        assert loaded.cached.exp == refreshed_token.exp
        verify(tfa_client, times=1).refresh_token("abc", "bearer")
        assert _persisted_two_factor(cache).exp == refreshed_token.exp
    finally:
        unstub()


def test_env_token_short_circuits_even_when_non_interactive(tmp_path: Path) -> None:
    """SB_SANDBOX_TWO_FACTOR_TOKEN_ID is honored regardless of interactivity:
    the CI path resolves a token without ever reaching the mint branch."""
    try:
        cache = FileTokenCache(tmp_path)
        tfa_client = mock(TwoFactorClient)

        loaded = load_sandbox_two_factor_token(
            cache=cache,
            mint_kwargs={"client": tfa_client, "bearer_token": "bearer"},
            env={"SB_SANDBOX_TWO_FACTOR_TOKEN_ID": "ci-token"},
            cache_key=_CACHE_KEY,
            interactive=False,
        )

        assert loaded.cached.id == "ci-token"
        verify(tfa_client, times=0).acquire_approved_token(...)
    finally:
        unstub()


def test_mint_raises_when_non_interactive_and_no_env_token(tmp_path: Path) -> None:
    """A non-interactive run with no SB_SANDBOX_TWO_FACTOR_TOKEN_ID fast-fails
    instead of polling for a human push approval that can never arrive."""
    try:
        cache = FileTokenCache(tmp_path)
        cache.save(
            _CACHE_KEY,
            CachedToken(
                access_token="bearer",
                refresh_token="refresh",
                expires_at=time.time() + 3600,
            ),
        )
        tfa_client = mock(TwoFactorClient)

        with pytest.raises(RuntimeError, match="SB_SANDBOX_TWO_FACTOR_TOKEN_ID"):
            load_sandbox_two_factor_token(
                cache=cache,
                mint_kwargs={"client": tfa_client, "bearer_token": "bearer"},
                env={},
                cache_key=_CACHE_KEY,
                interactive=False,
            )

        verify(tfa_client, times=0).acquire_approved_token(...)
    finally:
        unstub()


def test_mint_prints_push_approval_prompt_to_stderr(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The mint branch prints a push-approval prompt to stderr so the
    operator knows to approve the 2FA notification on their device."""
    try:
        cache = FileTokenCache(tmp_path)
        cache.save(
            _CACHE_KEY,
            CachedToken(
                access_token="bearer",
                refresh_token="refresh",
                expires_at=time.time() + 3600,
            ),
        )
        minted = Token(
            id="new-id",
            status=TokenStatus.APPROVED,
            iat=int(time.time()),
            exp=int(time.time() + 1800),
        )
        tfa_client = mock(TwoFactorClient)
        when(tfa_client).acquire_approved_token("bearer").thenReturn("new-id")
        when(tfa_client).get_token("new-id", "bearer").thenReturn(minted)

        _load(cache, tfa_client)

        assert "push notification" in capsys.readouterr().err.lower()
    finally:
        unstub()


def test_load_mints_when_cache_empty_and_persists(tmp_path: Path) -> None:
    """Empty cache falls through to mint; minted snapshot is persisted."""
    try:
        cache = FileTokenCache(tmp_path)
        cache.save(
            _CACHE_KEY,
            CachedToken(
                access_token="bearer",
                refresh_token="refresh",
                expires_at=time.time() + 3600,
            ),
        )
        minted = Token(
            id="new-id",
            status=TokenStatus.APPROVED,
            iat=int(time.time()),
            exp=int(time.time() + 1800),
        )
        tfa_client = mock(TwoFactorClient)
        when(tfa_client).acquire_approved_token("bearer").thenReturn("new-id")
        when(tfa_client).get_token("new-id", "bearer").thenReturn(minted)

        loaded = _load(cache, tfa_client)

        assert loaded.cached.id == "new-id"
        verify(tfa_client, times=1).acquire_approved_token("bearer")
        assert _persisted_two_factor(cache).id == "new-id"
    finally:
        unstub()
