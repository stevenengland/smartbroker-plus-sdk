"""Tests for TwoFactorTokenSource (sync cache-first 2FA source).

Cache hit — APPROVED token above 5-min safety margin returned unchanged.
Safety-margin refresh — PATCH; 404 falls back to mint; 401 propagates.
Mint fresh on no cached token; discard PENDING and mint fresh.
"""

import dataclasses
import logging
import time

import pytest
from mockito import mock, verify, when

from smartbroker_plus_sdk import CachedToken
from smartbroker_plus_sdk._auth._token_cache._cached_token import CachedTwoFactorToken
from smartbroker_plus_sdk._auth._token_cache._token_cache import TokenCache
from smartbroker_plus_sdk import TwoFactorClient
from smartbroker_plus_sdk import TwoFactorTokenSource
from smartbroker_plus_sdk import Token, TokenStatus
from smartbroker_plus_sdk.exceptions import (
    AuthenticationError,
    InteractiveApprovalRequired,
    NotFoundError,
    TwoFactorAuthFailedError,
    TwoFactorCause,
    TwoFactorError,
)

_BEARER = "bearer-token"
_CACHED_ID = "cached-2fa-id"
_CACHE_KEY = "test-profile"
_FRESH_IAT = 100
_FRESH_EXP = 9999
_MINT_LOGGER = "smartbroker_plus_sdk._auth._two_factor_token_source"


def _now() -> float:
    return time.time()


def _base_cached_token(two_factor: "CachedTwoFactorToken | None" = None) -> CachedToken:
    return CachedToken(
        access_token="at",
        refresh_token="rt",
        expires_at=_now() + 7200,
        two_factor=two_factor,
    )


def _fresh_token(token_id: str) -> Token:
    return Token(
        id=token_id, status=TokenStatus.APPROVED, iat=_FRESH_IAT, exp=_FRESH_EXP
    )


def _pending_token(token_id: str) -> Token:
    return Token(
        id=token_id,
        status=TokenStatus.PENDING,
        iat=_FRESH_IAT,
        exp=int(_now()) + 600,
    )


def _far_from_expiry_two_factor() -> CachedTwoFactorToken:
    """Approved token with far more than the safety margin left."""
    return CachedTwoFactorToken(
        id=_CACHED_ID,
        status="APPROVED",
        iat=int(_now()) - 60,
        exp=int(_now()) + 3600,
    )


def _make_source(client: TwoFactorClient, cache: TokenCache) -> TwoFactorTokenSource:
    return TwoFactorTokenSource(
        client=client,
        cache=cache,
        cache_key=_CACHE_KEY,
        poll_interval=1.0,
        timeout=60.0,
    )


class TestCacheHit:
    """Approved token above safety margin returned unchanged."""

    def test_returns_cached_id_when_approved_and_above_safety_margin(self, unstub):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        two_factor = CachedTwoFactorToken(
            id=_CACHED_ID,
            status="APPROVED",
            iat=int(_now()) - 60,
            exp=int(_now()) + 3600,
        )
        when(cache).load(_CACHE_KEY).thenReturn(_base_cached_token(two_factor))

        result = _make_source(client, cache).get(_BEARER)

        assert result == _CACHED_ID
        verify(client, times=0).refresh_token(...)
        verify(client, times=0).create_token(...)


class TestSafetyMarginRefresh:
    """Refresh via PATCH when within 5-min safety margin."""

    def test_refreshes_and_persists_when_within_safety_margin(self, unstub):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        near_exp = int(_now()) + 60
        two_factor = CachedTwoFactorToken(
            id=_CACHED_ID, status="APPROVED", iat=int(_now()) - 60, exp=near_exp
        )
        cached_token = _base_cached_token(two_factor)
        new_token = _fresh_token("refreshed-id")
        when(cache).load(_CACHE_KEY).thenReturn(cached_token)
        when(client).refresh_token(_CACHED_ID, _BEARER).thenReturn(new_token)
        when(cache).save(...)

        result = _make_source(client, cache).get(_BEARER)

        assert result == "refreshed-id"
        verify(client).refresh_token(_CACHED_ID, _BEARER)
        verify(cache).save(...)

    def test_falls_back_to_mint_on_refresh_404(self, unstub):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        near_exp = int(_now()) + 60
        two_factor = CachedTwoFactorToken(
            id=_CACHED_ID, status="APPROVED", iat=int(_now()) - 60, exp=near_exp
        )
        pending = _pending_token("minted-id")
        when(cache).load(_CACHE_KEY).thenReturn(_base_cached_token(two_factor))
        when(client).refresh_token(_CACHED_ID, _BEARER).thenRaise(NotFoundError("gone"))
        when(client).create_token(_BEARER).thenReturn(pending)
        when(client).get_token_status(pending.id, _BEARER).thenReturn(
            TokenStatus.APPROVED
        )
        when(cache).save(...)

        result = _make_source(client, cache).get(_BEARER)

        assert result == "minted-id"
        verify(client).create_token(_BEARER)

    def test_propagates_401_as_two_factor_auth_failed(self, unstub):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        near_exp = int(_now()) + 60
        two_factor = CachedTwoFactorToken(
            id=_CACHED_ID, status="APPROVED", iat=int(_now()) - 60, exp=near_exp
        )
        when(cache).load(_CACHE_KEY).thenReturn(_base_cached_token(two_factor))
        when(client).refresh_token(_CACHED_ID, _BEARER).thenRaise(
            AuthenticationError("401")
        )

        with pytest.raises(TwoFactorAuthFailedError):
            _make_source(client, cache).get(_BEARER)

    def test_falls_back_to_mint_when_refresh_returns_empty_id(self, unstub):
        """Refresh returning id=None triggers the empty-id guard and re-mints."""
        from smartbroker_plus_sdk import Token

        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        near_exp = int(_now()) + 60
        two_factor = CachedTwoFactorToken(
            id=_CACHED_ID, status="APPROVED", iat=int(_now()) - 60, exp=near_exp
        )
        empty_id_token = Token(
            id=None, status=TokenStatus.APPROVED, iat=_FRESH_IAT, exp=_FRESH_EXP
        )
        pending = _pending_token("fallback-id")
        when(cache).load(_CACHE_KEY).thenReturn(_base_cached_token(two_factor))
        when(client).refresh_token(_CACHED_ID, _BEARER).thenReturn(empty_id_token)
        when(client).create_token(_BEARER).thenReturn(pending)
        when(client).get_token_status(pending.id, _BEARER).thenReturn(
            TokenStatus.APPROVED
        )
        when(cache).save(...)

        result = _make_source(client, cache).get(_BEARER)

        assert result == "fallback-id"
        verify(client).create_token(_BEARER)


class TestForcedRefresh:
    """force_refresh bypasses the cache return and refreshes instead."""

    def test_refreshes_and_persists_when_cached_token_is_far_from_expiry(self, unstub):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        entry = _base_cached_token(_far_from_expiry_two_factor())
        when(cache).load(_CACHE_KEY).thenReturn(entry)
        when(client).refresh_token(_CACHED_ID, _BEARER).thenReturn(
            _fresh_token("rotated-id")
        )
        when(cache).save(...)

        result = _make_source(client, cache).get(_BEARER, force_refresh=True)

        assert result == "rotated-id"
        verify(client).refresh_token(_CACHED_ID, _BEARER)
        verify(cache).save(
            _CACHE_KEY,
            dataclasses.replace(
                entry,
                two_factor=CachedTwoFactorToken(
                    id="rotated-id",
                    status="APPROVED",
                    iat=_FRESH_IAT,
                    exp=_FRESH_EXP,
                ),
            ),
        )

    def test_explicit_false_keeps_cache_first_behaviour(self, unstub):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        when(cache).load(_CACHE_KEY).thenReturn(
            _base_cached_token(_far_from_expiry_two_factor())
        )

        result = _make_source(client, cache).get(_BEARER, force_refresh=False)

        assert result == _CACHED_ID
        verify(client, times=0).refresh_token(...)
        verify(client, times=0).create_token(...)
        verify(cache, times=0).save(...)

    def test_rejects_forcing_when_a_pre_approved_token_is_configured(self, unstub):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)

        source = TwoFactorTokenSource(
            client=client,
            cache=cache,
            cache_key=_CACHE_KEY,
            pre_approved_token_id="tok-123",
        )
        with pytest.raises(TwoFactorError) as excinfo:
            source.get(_BEARER, force_refresh=True)

        assert excinfo.value.cause is TwoFactorCause.INVALID_ARGUMENT
        verify(cache, times=0).load(...)
        verify(client, times=0).refresh_token(...)
        verify(client, times=0).create_token(...)

    def test_propagates_401_when_forced(self, unstub):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        two_factor = _far_from_expiry_two_factor()
        when(cache).load(_CACHE_KEY).thenReturn(_base_cached_token(two_factor))
        when(client).refresh_token(_CACHED_ID, _BEARER).thenRaise(
            AuthenticationError("401")
        )

        with pytest.raises(TwoFactorAuthFailedError):
            _make_source(client, cache).get(_BEARER, force_refresh=True)

    def test_falls_back_to_mint_and_notifies_when_forced_refresh_404s(self, unstub):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        two_factor = _far_from_expiry_two_factor()
        pending = _pending_token("minted-id")
        when(cache).load(_CACHE_KEY).thenReturn(_base_cached_token(two_factor))
        when(client).refresh_token(_CACHED_ID, _BEARER).thenRaise(NotFoundError("gone"))
        when(client).create_token(_BEARER).thenReturn(pending)
        when(client).get_token_status(pending.id, _BEARER).thenReturn(
            TokenStatus.APPROVED
        )
        when(cache).save(...)
        calls: list[str] = []

        result = _make_source(client, cache).get(
            _BEARER, on_pending=lambda: calls.append("pending"), force_refresh=True
        )

        assert result == "minted-id"
        assert calls == ["pending"]
        verify(client).create_token(_BEARER)

    def test_falls_back_to_mint_when_forced_refresh_returns_empty_id(self, unstub):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        two_factor = _far_from_expiry_two_factor()
        empty_id_token = Token(
            id=None, status=TokenStatus.APPROVED, iat=_FRESH_IAT, exp=_FRESH_EXP
        )
        pending = _pending_token("fallback-id")
        when(cache).load(_CACHE_KEY).thenReturn(_base_cached_token(two_factor))
        when(client).refresh_token(_CACHED_ID, _BEARER).thenReturn(empty_id_token)
        when(client).create_token(_BEARER).thenReturn(pending)
        when(client).get_token_status(pending.id, _BEARER).thenReturn(
            TokenStatus.APPROVED
        )
        when(cache).save(...)

        result = _make_source(client, cache).get(_BEARER, force_refresh=True)

        assert result == "fallback-id"
        verify(client).create_token(_BEARER)

    def test_raises_when_forced_fallback_needs_a_mint_and_non_interactive(
        self, unstub, caplog
    ):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        two_factor = _far_from_expiry_two_factor()
        when(cache).load(_CACHE_KEY).thenReturn(_base_cached_token(two_factor))
        when(client).refresh_token(_CACHED_ID, _BEARER).thenRaise(NotFoundError("gone"))

        source = TwoFactorTokenSource(
            client=client,
            cache=cache,
            cache_key=_CACHE_KEY,
            interactive=False,
        )
        with caplog.at_level(logging.WARNING, logger=_MINT_LOGGER):
            with pytest.raises(InteractiveApprovalRequired):
                source.get(_BEARER, force_refresh=True)

        assert "interactive=False" in caplog.text
        verify(client, times=0).create_token(...)


class TestSafetyMarginBoundary:
    """The safety margin is inclusive: exactly 300 seconds left refreshes."""

    def test_refreshes_when_exactly_the_safety_margin_remains(self, unstub):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        two_factor = CachedTwoFactorToken(
            id=_CACHED_ID, status="APPROVED", iat=400, exp=1000
        )
        when(cache).load(_CACHE_KEY).thenReturn(_base_cached_token(two_factor))
        when(client).refresh_token(_CACHED_ID, _BEARER).thenReturn(
            _fresh_token("rotated-id")
        )
        when(cache).save(...)

        source = TwoFactorTokenSource(
            client=client,
            cache=cache,
            cache_key=_CACHE_KEY,
            now=lambda: 700.0,
        )
        result = source.get(_BEARER)

        assert result == "rotated-id"
        verify(client).refresh_token(_CACHED_ID, _BEARER)

    def test_returns_cached_id_one_second_above_the_safety_margin(self, unstub):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        two_factor = CachedTwoFactorToken(
            id=_CACHED_ID, status="APPROVED", iat=400, exp=1001
        )
        when(cache).load(_CACHE_KEY).thenReturn(_base_cached_token(two_factor))

        source = TwoFactorTokenSource(
            client=client,
            cache=cache,
            cache_key=_CACHE_KEY,
            now=lambda: 700.0,
        )
        result = source.get(_BEARER)

        assert result == _CACHED_ID
        verify(client, times=0).refresh_token(...)


class TestPreApprovedTokenId:
    """pre_approved_token_id bypasses cache and token-service entirely."""

    def test_returns_pre_approved_id_without_cache_or_service(self, unstub):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)

        source = TwoFactorTokenSource(
            client=client,
            cache=cache,
            cache_key=_CACHE_KEY,
            pre_approved_token_id="tok-123",
        )
        result = source.get(_BEARER)

        assert result == "tok-123"
        verify(cache, times=0).load(...)
        verify(client, times=0).create_token(...)
        verify(client, times=0).refresh_token(...)


class TestInteractiveKnob:
    """interactive=False raises InteractiveApprovalRequired at mint branch."""

    def test_raises_when_non_interactive_and_mint_required(self, unstub, caplog):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        when(cache).load(_CACHE_KEY).thenReturn(_base_cached_token(two_factor=None))

        source = TwoFactorTokenSource(
            client=client,
            cache=cache,
            cache_key=_CACHE_KEY,
            interactive=False,
        )
        with caplog.at_level(logging.WARNING, logger=_MINT_LOGGER):
            with pytest.raises(InteractiveApprovalRequired):
                source.get(_BEARER)

        assert "interactive=False" in caplog.text
        verify(client, times=0).create_token(...)

    def test_raises_when_non_interactive_and_refresh_404(self, unstub, caplog):
        """interactive=False must raise when refresh-404 falls through to the mint branch."""
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        near_exp = int(_now()) + 60
        two_factor = CachedTwoFactorToken(
            id=_CACHED_ID, status="APPROVED", iat=int(_now()) - 60, exp=near_exp
        )
        when(cache).load(_CACHE_KEY).thenReturn(_base_cached_token(two_factor))
        when(client).refresh_token(_CACHED_ID, _BEARER).thenRaise(NotFoundError("gone"))

        source = TwoFactorTokenSource(
            client=client,
            cache=cache,
            cache_key=_CACHE_KEY,
            interactive=False,
        )
        with caplog.at_level(logging.WARNING, logger=_MINT_LOGGER):
            with pytest.raises(InteractiveApprovalRequired):
                source.get(_BEARER)

        assert "interactive=False" in caplog.text
        verify(client, times=0).create_token(...)

    def test_no_raise_when_non_interactive_and_cache_approved(self, unstub):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        two_factor = CachedTwoFactorToken(
            id=_CACHED_ID,
            status="APPROVED",
            iat=int(_now()) - 60,
            exp=int(_now()) + 3600,
        )
        when(cache).load(_CACHE_KEY).thenReturn(_base_cached_token(two_factor))

        source = TwoFactorTokenSource(
            client=client,
            cache=cache,
            cache_key=_CACHE_KEY,
            interactive=False,
        )
        result = source.get(_BEARER)

        assert result == _CACHED_ID

    def test_no_raise_when_non_interactive_and_pre_approved_set(self, unstub):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)

        source = TwoFactorTokenSource(
            client=client,
            cache=cache,
            cache_key=_CACHE_KEY,
            interactive=False,
            pre_approved_token_id="pre-tok",
        )
        result = source.get(_BEARER)

        assert result == "pre-tok"


class TestEvictTwoFactorFromCache:
    """Unit test for ``evict_two_factor_from_cache``."""

    def test_clears_two_factor_and_persists(self, unstub):
        from smartbroker_plus_sdk._auth._two_factor_token_source import (
            evict_two_factor_from_cache,
        )

        cache = mock(TokenCache)
        two_factor = CachedTwoFactorToken(
            id=_CACHED_ID, status="APPROVED", iat=100, exp=9999
        )
        bearer = _base_cached_token(two_factor)
        when(cache).save(_CACHE_KEY, ...)

        evict_two_factor_from_cache(cache, _CACHE_KEY, bearer)

        import dataclasses

        verify(cache).save(_CACHE_KEY, dataclasses.replace(bearer, two_factor=None))


class TestMintFresh:
    """Mint fresh; discard PENDING cached tokens."""

    def test_mints_when_no_cached_two_factor(self, unstub):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        cached_token = _base_cached_token(two_factor=None)
        pending = _pending_token("new-id")
        when(cache).load(_CACHE_KEY).thenReturn(cached_token)
        when(client).create_token(_BEARER).thenReturn(pending)
        when(client).get_token_status(pending.id, _BEARER).thenReturn(
            TokenStatus.APPROVED
        )
        when(cache).save(...)

        result = _make_source(client, cache).get(_BEARER)

        assert result == "new-id"
        verify(client).create_token(_BEARER)
        verify(cache).save(...)

    def test_discards_pending_and_mints_fresh(self, unstub):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        pending_2fa = CachedTwoFactorToken(
            id="old-pending",
            status="PENDING",
            iat=int(_now()) - 30,
            exp=int(_now()) + 600,
        )
        cached_token = _base_cached_token(pending_2fa)
        fresh = _pending_token("freshly-minted")
        when(cache).load(_CACHE_KEY).thenReturn(cached_token)
        when(client).create_token(_BEARER).thenReturn(fresh)
        when(client).get_token_status(fresh.id, _BEARER).thenReturn(
            TokenStatus.APPROVED
        )
        when(cache).save(...)

        result = _make_source(client, cache).get(_BEARER)

        assert result == "freshly-minted"
        verify(client).create_token(_BEARER)


class TestOnPending:
    """Push-time on_pending callback fires only when a device push is sent."""

    def test_fires_once_on_fresh_mint_and_drives_to_approved(self, unstub):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        cached_token = _base_cached_token(two_factor=None)
        pending = _pending_token("new-id")
        when(cache).load(_CACHE_KEY).thenReturn(cached_token)
        when(client).create_token(_BEARER).thenReturn(pending)
        when(client).get_token_status(pending.id, _BEARER).thenReturn(
            TokenStatus.APPROVED
        )
        when(cache).save(...)
        calls: list[str] = []

        result = _make_source(client, cache).get(
            _BEARER, on_pending=lambda: calls.append("pending")
        )

        assert result == "new-id"
        assert calls == ["pending"]
        verify(client).create_token(_BEARER)
        verify(cache).save(...)

    def test_fires_once_on_refresh_to_mint_fallback(self, unstub):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        near_exp = int(_now()) + 60
        two_factor = CachedTwoFactorToken(
            id=_CACHED_ID, status="APPROVED", iat=int(_now()) - 60, exp=near_exp
        )
        pending = _pending_token("minted-id")
        when(cache).load(_CACHE_KEY).thenReturn(_base_cached_token(two_factor))
        when(client).refresh_token(_CACHED_ID, _BEARER).thenRaise(NotFoundError("gone"))
        when(client).create_token(_BEARER).thenReturn(pending)
        when(client).get_token_status(pending.id, _BEARER).thenReturn(
            TokenStatus.APPROVED
        )
        when(cache).save(...)
        calls: list[str] = []

        result = _make_source(client, cache).get(
            _BEARER, on_pending=lambda: calls.append("pending")
        )

        assert result == "minted-id"
        assert calls == ["pending"]

    def test_not_called_on_cache_hit(self, unstub):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        two_factor = CachedTwoFactorToken(
            id=_CACHED_ID,
            status="APPROVED",
            iat=int(_now()) - 60,
            exp=int(_now()) + 3600,
        )
        when(cache).load(_CACHE_KEY).thenReturn(_base_cached_token(two_factor))
        calls: list[str] = []

        result = _make_source(client, cache).get(
            _BEARER, on_pending=lambda: calls.append("pending")
        )

        assert result == _CACHED_ID
        assert calls == []

    def test_not_called_on_pure_refresh(self, unstub):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        near_exp = int(_now()) + 60
        two_factor = CachedTwoFactorToken(
            id=_CACHED_ID, status="APPROVED", iat=int(_now()) - 60, exp=near_exp
        )
        when(cache).load(_CACHE_KEY).thenReturn(_base_cached_token(two_factor))
        when(client).refresh_token(_CACHED_ID, _BEARER).thenReturn(
            _fresh_token("refreshed-id")
        )
        when(cache).save(...)
        calls: list[str] = []

        result = _make_source(client, cache).get(
            _BEARER, on_pending=lambda: calls.append("pending")
        )

        assert result == "refreshed-id"
        assert calls == []

    def test_raising_callback_does_not_abort_approval(self, unstub, caplog):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        cached_token = _base_cached_token(two_factor=None)
        pending = _pending_token("new-id")
        when(cache).load(_CACHE_KEY).thenReturn(cached_token)
        when(client).create_token(_BEARER).thenReturn(pending)
        when(client).get_token_status(pending.id, _BEARER).thenReturn(
            TokenStatus.APPROVED
        )
        when(cache).save(...)

        def boom() -> None:
            raise RuntimeError("notifier down")

        with caplog.at_level(logging.WARNING, logger=_MINT_LOGGER):
            result = _make_source(client, cache).get(_BEARER, on_pending=boom)

        assert result == "new-id"
        assert "on_pending" in caplog.text


class TestInjectedSeams:
    """Injected sleep/now seams drive timing without touching real clocks."""

    def test_injected_sleep_used_between_polls(self, unstub):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        cached_token = _base_cached_token(two_factor=None)
        pending = _pending_token("new-id")
        when(cache).load(_CACHE_KEY).thenReturn(cached_token)
        when(client).create_token(_BEARER).thenReturn(pending)
        when(client).get_token_status(pending.id, _BEARER).thenReturn(
            TokenStatus.PENDING, TokenStatus.APPROVED
        )
        when(cache).save(...)
        slept: list[float] = []

        source = TwoFactorTokenSource(
            client=client,
            cache=cache,
            cache_key=_CACHE_KEY,
            poll_interval=1.0,
            timeout=60.0,
            sleep=slept.append,
        )
        result = source.get(_BEARER)

        assert result == "new-id"
        assert slept == [1.0]

    def test_injected_now_drives_branch_decision(self, unstub):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        two_factor = CachedTwoFactorToken(
            id=_CACHED_ID, status="APPROVED", iat=1_000, exp=2_000
        )
        when(cache).load(_CACHE_KEY).thenReturn(_base_cached_token(two_factor))

        source = TwoFactorTokenSource(
            client=client,
            cache=cache,
            cache_key=_CACHE_KEY,
            poll_interval=1.0,
            timeout=60.0,
            now=lambda: 1.0,
        )
        result = source.get(_BEARER)

        assert result == _CACHED_ID
        verify(client, times=0).refresh_token(...)
        verify(client, times=0).create_token(...)

    def test_injected_now_drives_poll_expiry(self, unstub):
        from smartbroker_plus_sdk.exceptions import TwoFactorTokenExpiredError

        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        cached_token = _base_cached_token(two_factor=None)
        pending = _pending_token("new-id")
        when(cache).load(_CACHE_KEY).thenReturn(cached_token)
        when(client).create_token(_BEARER).thenReturn(pending)

        source = TwoFactorTokenSource(
            client=client,
            cache=cache,
            cache_key=_CACHE_KEY,
            poll_interval=1.0,
            timeout=60.0,
            now=lambda: float(pending.exp) + 1.0,
        )
        with pytest.raises(TwoFactorTokenExpiredError):
            source.get(_BEARER)

    def test_existing_usage_unaffected_without_seams(self, unstub):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        cached_token = _base_cached_token(two_factor=None)
        pending = _pending_token("new-id")
        when(cache).load(_CACHE_KEY).thenReturn(cached_token)
        when(client).create_token(_BEARER).thenReturn(pending)
        when(client).get_token_status(pending.id, _BEARER).thenReturn(
            TokenStatus.APPROVED
        )
        when(cache).save(...)

        result = _make_source(client, cache).get(_BEARER)

        assert result == "new-id"


class TestRefreshOutcome:
    """Pure refresh-outcome decision (no mocking, no I/O)."""

    def test_returns_cached_token_when_id_present(self):
        from smartbroker_plus_sdk._auth._two_factor_token_source import refresh_outcome

        result = refresh_outcome(_fresh_token("refreshed"))

        assert result is not None
        assert result.id == "refreshed"

    def test_signals_mint_fallback_when_id_absent(self):
        from smartbroker_plus_sdk._auth._two_factor_token_source import refresh_outcome

        empty = Token(
            id=None, status=TokenStatus.APPROVED, iat=_FRESH_IAT, exp=_FRESH_EXP
        )

        assert refresh_outcome(empty) is None


class TestMintLogging:
    """Operator-visible INFO log emitted when the mint branch is entered."""

    def test_emits_info_log_when_entering_mint_branch(self, unstub, caplog):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        cached_token = _base_cached_token(two_factor=None)
        pending = _pending_token("new-id")
        when(cache).load(_CACHE_KEY).thenReturn(cached_token)
        when(client).create_token(_BEARER).thenReturn(pending)
        when(client).get_token_status(pending.id, _BEARER).thenReturn(
            TokenStatus.APPROVED
        )
        when(cache).save(...)

        with caplog.at_level(logging.INFO, logger=_MINT_LOGGER):
            _make_source(client, cache).get(_BEARER)

        records = [
            r
            for r in caplog.records
            if r.name == _MINT_LOGGER and r.levelno == logging.INFO
        ]
        assert records, "expected an INFO record from the 2FA cascade on mint entry"
        assert any("waiting for 2FA approval" in r.getMessage() for r in records)

    def test_does_not_emit_info_log_on_cache_hit(self, unstub, caplog):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        two_factor = CachedTwoFactorToken(
            id=_CACHED_ID,
            status=TokenStatus.APPROVED.value,
            iat=int(_now()) - 30,
            exp=int(_now()) + 7200,
        )
        when(cache).load(_CACHE_KEY).thenReturn(_base_cached_token(two_factor))

        with caplog.at_level(logging.INFO, logger=_MINT_LOGGER):
            _make_source(client, cache).get(_BEARER)

        assert not any(
            "waiting for 2FA approval" in r.getMessage()
            for r in caplog.records
            if r.name == _MINT_LOGGER
        )


class TestConcurrentBearerRefresh:
    """A bearer refresh landing during approval survives the 2FA write-back."""

    def test_mint_merges_onto_the_entry_read_after_approval(self, unstub):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        stale = _base_cached_token(two_factor=None)
        refreshed = dataclasses.replace(
            stale, access_token="rotated-at", refresh_token="rotated-rt"
        )
        pending = _pending_token("minted-id")
        when(cache).load(_CACHE_KEY).thenReturn(stale).thenReturn(refreshed)
        when(client).create_token(_BEARER).thenReturn(pending)
        when(client).get_token_status(pending.id, _BEARER).thenReturn(
            TokenStatus.APPROVED
        )
        when(cache).save(...)

        result = _make_source(client, cache).get(_BEARER)

        assert result == "minted-id"
        verify(cache).save(
            _CACHE_KEY,
            dataclasses.replace(
                refreshed,
                two_factor=CachedTwoFactorToken(
                    id="minted-id",
                    status="APPROVED",
                    iat=pending.iat,
                    exp=pending.exp,
                ),
            ),
        )

    def test_refresh_merges_onto_the_entry_read_after_the_patch(self, unstub):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        two_factor = CachedTwoFactorToken(
            id=_CACHED_ID,
            status="APPROVED",
            iat=int(_now()) - 60,
            exp=int(_now()) + 60,
        )
        stale = _base_cached_token(two_factor)
        refreshed = dataclasses.replace(
            stale, access_token="rotated-at", refresh_token="rotated-rt"
        )
        when(cache).load(_CACHE_KEY).thenReturn(stale).thenReturn(refreshed)
        when(client).refresh_token(_CACHED_ID, _BEARER).thenReturn(
            _fresh_token("refreshed-id")
        )
        when(cache).save(...)

        result = _make_source(client, cache).get(_BEARER)

        assert result == "refreshed-id"
        verify(cache).save(
            _CACHE_KEY,
            dataclasses.replace(
                refreshed,
                two_factor=CachedTwoFactorToken(
                    id="refreshed-id",
                    status="APPROVED",
                    iat=_FRESH_IAT,
                    exp=_FRESH_EXP,
                ),
            ),
        )

    def test_mint_does_not_resurrect_an_entry_deleted_during_approval(self, unstub):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        stale = _base_cached_token(two_factor=None)
        pending = _pending_token("minted-id")
        when(cache).load(_CACHE_KEY).thenReturn(stale).thenReturn(None)
        when(client).create_token(_BEARER).thenReturn(pending)
        when(client).get_token_status(pending.id, _BEARER).thenReturn(
            TokenStatus.APPROVED
        )

        result = _make_source(client, cache).get(_BEARER)

        assert result == "minted-id"
        verify(cache, times=0).save(...)

    def test_refresh_does_not_resurrect_an_entry_deleted_during_the_patch(self, unstub):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        two_factor = CachedTwoFactorToken(
            id=_CACHED_ID,
            status="APPROVED",
            iat=int(_now()) - 60,
            exp=int(_now()) + 60,
        )
        when(cache).load(_CACHE_KEY).thenReturn(
            _base_cached_token(two_factor)
        ).thenReturn(None)
        when(client).refresh_token(_CACHED_ID, _BEARER).thenReturn(
            _fresh_token("refreshed-id")
        )

        result = _make_source(client, cache).get(_BEARER)

        assert result == "refreshed-id"
        verify(cache, times=0).save(...)

    def test_a_missing_entry_still_fails_the_no_session_guard(self, unstub):
        client = mock(TwoFactorClient)
        cache = mock(TokenCache)
        pending = _pending_token("minted-id")
        when(cache).load(_CACHE_KEY).thenReturn(None)
        when(client).create_token(_BEARER).thenReturn(pending)
        when(client).get_token_status(pending.id, _BEARER).thenReturn(
            TokenStatus.APPROVED
        )

        result = _make_source(client, cache).get(_BEARER)

        assert result == "minted-id"
        verify(cache, times=0).save(...)
