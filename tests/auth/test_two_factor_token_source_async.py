"""Async parity tests for AsyncTwoFactorTokenSource.

Mirrors test_two_factor_token_source.py; all conditions use the async variant.
"""

import dataclasses
import logging
import time

import pytest
from mockito import mock, verify, when

from smartbroker_plus_sdk._auth._token_cache._cached_token import CachedTwoFactorToken
from smartbroker_plus_sdk._auth._token_cache._token_cache import TokenCache
from smartbroker_plus_sdk import AsyncTwoFactorClient
from smartbroker_plus_sdk import AsyncTwoFactorTokenSource
from smartbroker_plus_sdk import Token, TokenStatus
from smartbroker_plus_sdk.exceptions import (
    AuthenticationError,
    InteractiveApprovalRequired,
    NotFoundError,
    TwoFactorAuthFailedError,
    TwoFactorCause,
    TwoFactorError,
)
from tests.auth.test_two_factor_token_source import (
    _BEARER,
    _CACHE_KEY,
    _CACHED_ID,
    _FRESH_EXP,
    _FRESH_IAT,
    _base_cached_token,
    _fresh_token,
    _pending_token,
)

_MINT_LOGGER = "smartbroker_plus_sdk._auth._two_factor_token_source_async"


def _far_from_expiry_two_factor() -> CachedTwoFactorToken:
    """Approved token with far more than the safety margin left."""
    return CachedTwoFactorToken(
        id=_CACHED_ID,
        status="APPROVED",
        iat=int(time.time()) - 60,
        exp=int(time.time()) + 3600,
    )


def _make_async_source(
    client: AsyncTwoFactorClient, cache: TokenCache
) -> AsyncTwoFactorTokenSource:
    return AsyncTwoFactorTokenSource(
        client=client,
        cache=cache,
        cache_key=_CACHE_KEY,
        poll_interval=1.0,
        timeout=60.0,
    )


class TestAsyncCacheHit:
    """Async cache hit — APPROVED above safety margin."""

    @pytest.mark.asyncio
    async def test_returns_cached_id_when_approved_and_above_safety_margin(
        self, unstub
    ):
        client = mock(AsyncTwoFactorClient)
        cache = mock(TokenCache)
        two_factor = CachedTwoFactorToken(
            id=_CACHED_ID,
            status="APPROVED",
            iat=int(time.time()) - 60,
            exp=int(time.time()) + 3600,
        )
        when(cache).load(_CACHE_KEY).thenReturn(_base_cached_token(two_factor))

        result = await _make_async_source(client, cache).get(_BEARER)

        assert result == _CACHED_ID
        verify(client, times=0).refresh_token(...)
        verify(client, times=0).create_token(...)


class TestAsyncSafetyMarginRefresh:
    """Async refresh via PATCH within safety margin."""

    @pytest.mark.asyncio
    async def test_refreshes_and_persists_when_within_safety_margin(self, unstub):
        client = mock(AsyncTwoFactorClient)
        cache = mock(TokenCache)
        near_exp = int(time.time()) + 60
        two_factor = CachedTwoFactorToken(
            id=_CACHED_ID, status="APPROVED", iat=int(time.time()) - 60, exp=near_exp
        )
        new_token = _fresh_token("refreshed-id")
        when(cache).load(_CACHE_KEY).thenReturn(_base_cached_token(two_factor))
        when(client).refresh_token(_CACHED_ID, _BEARER).thenReturn(new_token)
        when(cache).save(...)

        result = await _make_async_source(client, cache).get(_BEARER)

        assert result == "refreshed-id"
        verify(client).refresh_token(_CACHED_ID, _BEARER)
        verify(cache).save(...)

    @pytest.mark.asyncio
    async def test_falls_back_to_mint_on_refresh_404(self, unstub):
        client = mock(AsyncTwoFactorClient)
        cache = mock(TokenCache)
        near_exp = int(time.time()) + 60
        two_factor = CachedTwoFactorToken(
            id=_CACHED_ID, status="APPROVED", iat=int(time.time()) - 60, exp=near_exp
        )
        pending = _pending_token("minted-id")
        when(cache).load(_CACHE_KEY).thenReturn(_base_cached_token(two_factor))
        when(client).refresh_token(_CACHED_ID, _BEARER).thenRaise(NotFoundError("gone"))
        when(client).create_token(_BEARER).thenReturn(pending)
        when(client).get_token_status(pending.id, _BEARER).thenReturn(
            TokenStatus.APPROVED
        )
        when(cache).save(...)

        result = await _make_async_source(client, cache).get(_BEARER)

        assert result == "minted-id"
        verify(client).create_token(_BEARER)

    @pytest.mark.asyncio
    async def test_propagates_401_as_two_factor_auth_failed(self, unstub):
        client = mock(AsyncTwoFactorClient)
        cache = mock(TokenCache)
        near_exp = int(time.time()) + 60
        two_factor = CachedTwoFactorToken(
            id=_CACHED_ID, status="APPROVED", iat=int(time.time()) - 60, exp=near_exp
        )
        when(cache).load(_CACHE_KEY).thenReturn(_base_cached_token(two_factor))
        when(client).refresh_token(_CACHED_ID, _BEARER).thenRaise(
            AuthenticationError("401")
        )

        with pytest.raises(TwoFactorAuthFailedError):
            await _make_async_source(client, cache).get(_BEARER)

    @pytest.mark.asyncio
    async def test_falls_back_to_mint_when_refresh_returns_empty_id(self, unstub):
        """Refresh returning id=None triggers the empty-id guard and re-mints."""
        from tests.auth.test_two_factor_token_source import _FRESH_EXP, _FRESH_IAT

        client = mock(AsyncTwoFactorClient)
        cache = mock(TokenCache)
        near_exp = int(time.time()) + 60
        two_factor = CachedTwoFactorToken(
            id=_CACHED_ID, status="APPROVED", iat=int(time.time()) - 60, exp=near_exp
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

        result = await _make_async_source(client, cache).get(_BEARER)

        assert result == "fallback-id"


class TestAsyncForcedRefresh:
    """Async force_refresh bypasses the cache return and refreshes instead."""

    @pytest.mark.asyncio
    async def test_refreshes_and_persists_when_cached_token_is_far_from_expiry(
        self, unstub
    ):
        client = mock(AsyncTwoFactorClient)
        cache = mock(TokenCache)
        entry = _base_cached_token(_far_from_expiry_two_factor())
        when(cache).load(_CACHE_KEY).thenReturn(entry)
        when(client).refresh_token(_CACHED_ID, _BEARER).thenReturn(
            _fresh_token("rotated-id")
        )
        when(cache).save(...)

        result = await _make_async_source(client, cache).get(
            _BEARER, force_refresh=True
        )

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

    @pytest.mark.asyncio
    async def test_explicit_false_keeps_cache_first_behaviour(self, unstub):
        client = mock(AsyncTwoFactorClient)
        cache = mock(TokenCache)
        when(cache).load(_CACHE_KEY).thenReturn(
            _base_cached_token(_far_from_expiry_two_factor())
        )

        result = await _make_async_source(client, cache).get(
            _BEARER, force_refresh=False
        )

        assert result == _CACHED_ID
        verify(client, times=0).refresh_token(...)
        verify(client, times=0).create_token(...)
        verify(cache, times=0).save(...)

    @pytest.mark.asyncio
    async def test_rejects_forcing_when_a_pre_approved_token_is_configured(
        self, unstub
    ):
        client = mock(AsyncTwoFactorClient)
        cache = mock(TokenCache)

        source = AsyncTwoFactorTokenSource(
            client=client,
            cache=cache,
            cache_key=_CACHE_KEY,
            pre_approved_token_id="tok-123",
        )
        with pytest.raises(TwoFactorError) as excinfo:
            await source.get(_BEARER, force_refresh=True)

        assert excinfo.value.cause is TwoFactorCause.INVALID_ARGUMENT
        verify(cache, times=0).load(...)
        verify(client, times=0).refresh_token(...)
        verify(client, times=0).create_token(...)

    @pytest.mark.asyncio
    async def test_propagates_401_when_forced(self, unstub):
        client = mock(AsyncTwoFactorClient)
        cache = mock(TokenCache)
        two_factor = _far_from_expiry_two_factor()
        when(cache).load(_CACHE_KEY).thenReturn(_base_cached_token(two_factor))
        when(client).refresh_token(_CACHED_ID, _BEARER).thenRaise(
            AuthenticationError("401")
        )

        with pytest.raises(TwoFactorAuthFailedError):
            await _make_async_source(client, cache).get(_BEARER, force_refresh=True)

    @pytest.mark.asyncio
    async def test_falls_back_to_mint_and_notifies_when_forced_refresh_404s(
        self, unstub
    ):
        client = mock(AsyncTwoFactorClient)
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

        result = await _make_async_source(client, cache).get(
            _BEARER, on_pending=lambda: calls.append("pending"), force_refresh=True
        )

        assert result == "minted-id"
        assert calls == ["pending"]
        verify(client).create_token(_BEARER)

    @pytest.mark.asyncio
    async def test_falls_back_to_mint_when_forced_refresh_returns_empty_id(
        self, unstub
    ):
        client = mock(AsyncTwoFactorClient)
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

        result = await _make_async_source(client, cache).get(
            _BEARER, force_refresh=True
        )

        assert result == "fallback-id"
        verify(client).create_token(_BEARER)

    @pytest.mark.asyncio
    async def test_raises_when_forced_fallback_needs_a_mint_and_non_interactive(
        self, unstub, caplog
    ):
        client = mock(AsyncTwoFactorClient)
        cache = mock(TokenCache)
        two_factor = _far_from_expiry_two_factor()
        when(cache).load(_CACHE_KEY).thenReturn(_base_cached_token(two_factor))
        when(client).refresh_token(_CACHED_ID, _BEARER).thenRaise(NotFoundError("gone"))

        source = AsyncTwoFactorTokenSource(
            client=client,
            cache=cache,
            cache_key=_CACHE_KEY,
            interactive=False,
        )
        with caplog.at_level(logging.WARNING, logger=_MINT_LOGGER):
            with pytest.raises(InteractiveApprovalRequired):
                await source.get(_BEARER, force_refresh=True)

        assert "interactive=False" in caplog.text
        verify(client, times=0).create_token(...)


class TestAsyncSafetyMarginBoundary:
    """Async: the safety margin is inclusive; exactly 300 seconds refreshes."""

    @pytest.mark.asyncio
    async def test_refreshes_when_exactly_the_safety_margin_remains(self, unstub):
        client = mock(AsyncTwoFactorClient)
        cache = mock(TokenCache)
        two_factor = CachedTwoFactorToken(
            id=_CACHED_ID, status="APPROVED", iat=400, exp=1000
        )
        when(cache).load(_CACHE_KEY).thenReturn(_base_cached_token(two_factor))
        when(client).refresh_token(_CACHED_ID, _BEARER).thenReturn(
            _fresh_token("rotated-id")
        )
        when(cache).save(...)

        source = AsyncTwoFactorTokenSource(
            client=client,
            cache=cache,
            cache_key=_CACHE_KEY,
            now=lambda: 700.0,
        )
        result = await source.get(_BEARER)

        assert result == "rotated-id"
        verify(client).refresh_token(_CACHED_ID, _BEARER)

    @pytest.mark.asyncio
    async def test_returns_cached_id_one_second_above_the_safety_margin(self, unstub):
        client = mock(AsyncTwoFactorClient)
        cache = mock(TokenCache)
        two_factor = CachedTwoFactorToken(
            id=_CACHED_ID, status="APPROVED", iat=400, exp=1001
        )
        when(cache).load(_CACHE_KEY).thenReturn(_base_cached_token(two_factor))

        source = AsyncTwoFactorTokenSource(
            client=client,
            cache=cache,
            cache_key=_CACHE_KEY,
            now=lambda: 700.0,
        )
        result = await source.get(_BEARER)

        assert result == _CACHED_ID
        verify(client, times=0).refresh_token(...)


class TestAsyncPreApprovedTokenId:
    """pre_approved_token_id bypasses cache and token-service in async."""

    @pytest.mark.asyncio
    async def test_returns_pre_approved_id_without_cache_or_service(self, unstub):
        client = mock(AsyncTwoFactorClient)
        cache = mock(TokenCache)

        source = AsyncTwoFactorTokenSource(
            client=client,
            cache=cache,
            cache_key=_CACHE_KEY,
            pre_approved_token_id="async-tok",
        )
        result = await source.get(_BEARER)

        assert result == "async-tok"
        verify(cache, times=0).load(...)
        verify(client, times=0).create_token(...)
        verify(client, times=0).refresh_token(...)


class TestAsyncInteractiveKnob:
    """interactive=False raises InteractiveApprovalRequired at async mint branch."""

    @pytest.mark.asyncio
    async def test_raises_when_non_interactive_and_mint_required(self, unstub, caplog):
        client = mock(AsyncTwoFactorClient)
        cache = mock(TokenCache)
        when(cache).load(_CACHE_KEY).thenReturn(_base_cached_token(two_factor=None))

        source = AsyncTwoFactorTokenSource(
            client=client,
            cache=cache,
            cache_key=_CACHE_KEY,
            interactive=False,
        )
        with caplog.at_level(logging.WARNING, logger=_MINT_LOGGER):
            with pytest.raises(InteractiveApprovalRequired):
                await source.get(_BEARER)

        assert "interactive=False" in caplog.text
        verify(client, times=0).create_token(...)

    @pytest.mark.asyncio
    async def test_raises_when_non_interactive_and_refresh_404(self, unstub, caplog):
        """interactive=False must raise when refresh-404 falls through to the mint branch."""
        client = mock(AsyncTwoFactorClient)
        cache = mock(TokenCache)
        near_exp = int(time.time()) + 60
        two_factor = CachedTwoFactorToken(
            id=_CACHED_ID, status="APPROVED", iat=int(time.time()) - 60, exp=near_exp
        )
        when(cache).load(_CACHE_KEY).thenReturn(_base_cached_token(two_factor))
        when(client).refresh_token(_CACHED_ID, _BEARER).thenRaise(NotFoundError("gone"))

        source = AsyncTwoFactorTokenSource(
            client=client,
            cache=cache,
            cache_key=_CACHE_KEY,
            interactive=False,
        )
        with caplog.at_level(logging.WARNING, logger=_MINT_LOGGER):
            with pytest.raises(InteractiveApprovalRequired):
                await source.get(_BEARER)

        assert "interactive=False" in caplog.text

        verify(client, times=0).create_token(...)

    @pytest.mark.asyncio
    async def test_no_raise_when_non_interactive_and_cache_approved(self, unstub):
        client = mock(AsyncTwoFactorClient)
        cache = mock(TokenCache)
        two_factor = CachedTwoFactorToken(
            id=_CACHED_ID,
            status="APPROVED",
            iat=int(time.time()) - 60,
            exp=int(time.time()) + 3600,
        )
        when(cache).load(_CACHE_KEY).thenReturn(_base_cached_token(two_factor))

        source = AsyncTwoFactorTokenSource(
            client=client,
            cache=cache,
            cache_key=_CACHE_KEY,
            interactive=False,
        )
        result = await source.get(_BEARER)

        assert result == _CACHED_ID

    @pytest.mark.asyncio
    async def test_no_raise_when_non_interactive_and_pre_approved_set(self, unstub):
        client = mock(AsyncTwoFactorClient)
        cache = mock(TokenCache)

        source = AsyncTwoFactorTokenSource(
            client=client,
            cache=cache,
            cache_key=_CACHE_KEY,
            interactive=False,
            pre_approved_token_id="pre-async-tok",
        )
        result = await source.get(_BEARER)

        assert result == "pre-async-tok"


class TestAsyncMintFresh:
    """Async mint fresh; discard PENDING cached tokens."""

    @pytest.mark.asyncio
    async def test_mints_when_no_cached_two_factor(self, unstub):
        client = mock(AsyncTwoFactorClient)
        cache = mock(TokenCache)
        cached_token = _base_cached_token(two_factor=None)
        pending = _pending_token("new-id")
        when(cache).load(_CACHE_KEY).thenReturn(cached_token)
        when(client).create_token(_BEARER).thenReturn(pending)
        when(client).get_token_status(pending.id, _BEARER).thenReturn(
            TokenStatus.APPROVED
        )
        when(cache).save(...)

        result = await _make_async_source(client, cache).get(_BEARER)

        assert result == "new-id"
        verify(client).create_token(_BEARER)
        verify(cache).save(...)

    @pytest.mark.asyncio
    async def test_discards_pending_and_mints_fresh(self, unstub):
        client = mock(AsyncTwoFactorClient)
        cache = mock(TokenCache)
        pending_2fa = CachedTwoFactorToken(
            id="old-pending",
            status="PENDING",
            iat=int(time.time()) - 30,
            exp=int(time.time()) + 600,
        )
        cached_token = _base_cached_token(pending_2fa)
        fresh = _pending_token("freshly-minted")
        when(cache).load(_CACHE_KEY).thenReturn(cached_token)
        when(client).create_token(_BEARER).thenReturn(fresh)
        when(client).get_token_status(fresh.id, _BEARER).thenReturn(
            TokenStatus.APPROVED
        )
        when(cache).save(...)

        result = await _make_async_source(client, cache).get(_BEARER)

        assert result == "freshly-minted"
        verify(client).create_token(_BEARER)


class TestAsyncOnPending:
    """Push-time on_pending callback fires only when a device push is sent."""

    @pytest.mark.asyncio
    async def test_fires_once_on_fresh_mint_and_drives_to_approved(self, unstub):
        client = mock(AsyncTwoFactorClient)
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

        result = await _make_async_source(client, cache).get(
            _BEARER, on_pending=lambda: calls.append("pending")
        )

        assert result == "new-id"
        assert calls == ["pending"]
        verify(client).create_token(_BEARER)
        verify(cache).save(...)

    @pytest.mark.asyncio
    async def test_fires_once_on_refresh_to_mint_fallback(self, unstub):
        client = mock(AsyncTwoFactorClient)
        cache = mock(TokenCache)
        near_exp = int(time.time()) + 60
        two_factor = CachedTwoFactorToken(
            id=_CACHED_ID, status="APPROVED", iat=int(time.time()) - 60, exp=near_exp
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

        result = await _make_async_source(client, cache).get(
            _BEARER, on_pending=lambda: calls.append("pending")
        )

        assert result == "minted-id"
        assert calls == ["pending"]

    @pytest.mark.asyncio
    async def test_not_called_on_cache_hit(self, unstub):
        client = mock(AsyncTwoFactorClient)
        cache = mock(TokenCache)
        two_factor = CachedTwoFactorToken(
            id=_CACHED_ID,
            status="APPROVED",
            iat=int(time.time()) - 60,
            exp=int(time.time()) + 3600,
        )
        when(cache).load(_CACHE_KEY).thenReturn(_base_cached_token(two_factor))
        calls: list[str] = []

        result = await _make_async_source(client, cache).get(
            _BEARER, on_pending=lambda: calls.append("pending")
        )

        assert result == _CACHED_ID
        assert calls == []

    @pytest.mark.asyncio
    async def test_not_called_on_pure_refresh(self, unstub):
        client = mock(AsyncTwoFactorClient)
        cache = mock(TokenCache)
        near_exp = int(time.time()) + 60
        two_factor = CachedTwoFactorToken(
            id=_CACHED_ID, status="APPROVED", iat=int(time.time()) - 60, exp=near_exp
        )
        when(cache).load(_CACHE_KEY).thenReturn(_base_cached_token(two_factor))
        when(client).refresh_token(_CACHED_ID, _BEARER).thenReturn(
            _fresh_token("refreshed-id")
        )
        when(cache).save(...)
        calls: list[str] = []

        result = await _make_async_source(client, cache).get(
            _BEARER, on_pending=lambda: calls.append("pending")
        )

        assert result == "refreshed-id"
        assert calls == []

    @pytest.mark.asyncio
    async def test_raising_callback_does_not_abort_approval(self, unstub, caplog):
        client = mock(AsyncTwoFactorClient)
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
            result = await _make_async_source(client, cache).get(
                _BEARER, on_pending=boom
            )

        assert result == "new-id"
        assert "on_pending" in caplog.text


class TestAsyncInjectedSeams:
    """Injected sleep/now seams drive timing without touching real clocks."""

    @pytest.mark.asyncio
    async def test_injected_sleep_used_between_polls(self, unstub):
        client = mock(AsyncTwoFactorClient)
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

        async def fake_sleep(delay: float) -> None:
            slept.append(delay)

        source = AsyncTwoFactorTokenSource(
            client=client,
            cache=cache,
            cache_key=_CACHE_KEY,
            poll_interval=1.0,
            timeout=60.0,
            sleep=fake_sleep,
        )
        result = await source.get(_BEARER)

        assert result == "new-id"
        assert slept == [1.0]

    @pytest.mark.asyncio
    async def test_injected_now_drives_branch_decision(self, unstub):
        client = mock(AsyncTwoFactorClient)
        cache = mock(TokenCache)
        two_factor = CachedTwoFactorToken(
            id=_CACHED_ID, status="APPROVED", iat=1_000, exp=2_000
        )
        when(cache).load(_CACHE_KEY).thenReturn(_base_cached_token(two_factor))

        source = AsyncTwoFactorTokenSource(
            client=client,
            cache=cache,
            cache_key=_CACHE_KEY,
            poll_interval=1.0,
            timeout=60.0,
            now=lambda: 1.0,
        )
        result = await source.get(_BEARER)

        assert result == _CACHED_ID
        verify(client, times=0).refresh_token(...)
        verify(client, times=0).create_token(...)

    @pytest.mark.asyncio
    async def test_injected_now_drives_poll_expiry(self, unstub):
        from smartbroker_plus_sdk.exceptions import TwoFactorTokenExpiredError

        client = mock(AsyncTwoFactorClient)
        cache = mock(TokenCache)
        cached_token = _base_cached_token(two_factor=None)
        pending = _pending_token("new-id")
        when(cache).load(_CACHE_KEY).thenReturn(cached_token)
        when(client).create_token(_BEARER).thenReturn(pending)

        source = AsyncTwoFactorTokenSource(
            client=client,
            cache=cache,
            cache_key=_CACHE_KEY,
            poll_interval=1.0,
            timeout=60.0,
            now=lambda: float(pending.exp) + 1.0,
        )
        with pytest.raises(TwoFactorTokenExpiredError):
            await source.get(_BEARER)

    @pytest.mark.asyncio
    async def test_existing_usage_unaffected_without_seams(self, unstub):
        client = mock(AsyncTwoFactorClient)
        cache = mock(TokenCache)
        cached_token = _base_cached_token(two_factor=None)
        pending = _pending_token("new-id")
        when(cache).load(_CACHE_KEY).thenReturn(cached_token)
        when(client).create_token(_BEARER).thenReturn(pending)
        when(client).get_token_status(pending.id, _BEARER).thenReturn(
            TokenStatus.APPROVED
        )
        when(cache).save(...)

        result = await _make_async_source(client, cache).get(_BEARER)

        assert result == "new-id"


class TestAsyncMintLogging:
    """Operator-visible INFO log emitted when the async mint branch is entered."""

    @pytest.mark.asyncio
    async def test_emits_info_log_when_entering_mint_branch(self, unstub, caplog):
        client = mock(AsyncTwoFactorClient)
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
            await _make_async_source(client, cache).get(_BEARER)

        records = [
            r
            for r in caplog.records
            if r.name == _MINT_LOGGER and r.levelno == logging.INFO
        ]
        assert (
            records
        ), "expected an INFO record from the async 2FA cascade on mint entry"
        assert any("waiting for 2FA approval" in r.getMessage() for r in records)


class TestAsyncConcurrentBearerRefresh:
    """Async: a bearer refresh landing during approval survives the write-back."""

    @pytest.mark.asyncio
    async def test_mint_merges_onto_the_entry_read_after_approval(self, unstub):
        client = mock(AsyncTwoFactorClient)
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

        result = await _make_async_source(client, cache).get(_BEARER)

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

    @pytest.mark.asyncio
    async def test_refresh_merges_onto_the_entry_read_after_the_patch(self, unstub):
        client = mock(AsyncTwoFactorClient)
        cache = mock(TokenCache)
        two_factor = CachedTwoFactorToken(
            id=_CACHED_ID,
            status="APPROVED",
            iat=int(time.time()) - 60,
            exp=int(time.time()) + 60,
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

        result = await _make_async_source(client, cache).get(_BEARER)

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

    @pytest.mark.asyncio
    async def test_mint_does_not_resurrect_an_entry_deleted_during_approval(
        self, unstub
    ):
        client = mock(AsyncTwoFactorClient)
        cache = mock(TokenCache)
        stale = _base_cached_token(two_factor=None)
        pending = _pending_token("minted-id")
        when(cache).load(_CACHE_KEY).thenReturn(stale).thenReturn(None)
        when(client).create_token(_BEARER).thenReturn(pending)
        when(client).get_token_status(pending.id, _BEARER).thenReturn(
            TokenStatus.APPROVED
        )

        result = await _make_async_source(client, cache).get(_BEARER)

        assert result == "minted-id"
        verify(cache, times=0).save(...)

    @pytest.mark.asyncio
    async def test_refresh_does_not_resurrect_an_entry_deleted_during_the_patch(
        self, unstub
    ):
        client = mock(AsyncTwoFactorClient)
        cache = mock(TokenCache)
        two_factor = CachedTwoFactorToken(
            id=_CACHED_ID,
            status="APPROVED",
            iat=int(time.time()) - 60,
            exp=int(time.time()) + 60,
        )
        when(cache).load(_CACHE_KEY).thenReturn(
            _base_cached_token(two_factor)
        ).thenReturn(None)
        when(client).refresh_token(_CACHED_ID, _BEARER).thenReturn(
            _fresh_token("refreshed-id")
        )

        result = await _make_async_source(client, cache).get(_BEARER)

        assert result == "refreshed-id"
        verify(cache, times=0).save(...)

    @pytest.mark.asyncio
    async def test_a_missing_entry_still_fails_the_no_session_guard(self, unstub):
        client = mock(AsyncTwoFactorClient)
        cache = mock(TokenCache)
        pending = _pending_token("minted-id")
        when(cache).load(_CACHE_KEY).thenReturn(None)
        when(client).create_token(_BEARER).thenReturn(pending)
        when(client).get_token_status(pending.id, _BEARER).thenReturn(
            TokenStatus.APPROVED
        )

        result = await _make_async_source(client, cache).get(_BEARER)

        assert result == "minted-id"
        verify(cache, times=0).save(...)
