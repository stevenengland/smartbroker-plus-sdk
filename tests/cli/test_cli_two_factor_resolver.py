"""Tests for the 2FA resolver helper."""

import time
from dataclasses import dataclass

import pytest
from mockito import mock, verify, when

import smartbroker_plus_sdk._cli._two_factor_resolver as resolver_mod
from smartbroker_plus_sdk import CachedToken
from smartbroker_plus_sdk._auth._token_cache._cached_token import CachedTwoFactorToken
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._not_configured_error import NotConfiguredError
from smartbroker_plus_sdk._cli._two_factor_resolver import (
    TWO_FACTOR_MISSING_POINTER,
    resolve_two_factor_source,
)
from smartbroker_plus_sdk.exceptions import SessionInvalidCause, SessionInvalidError

_SWITCH = "TWO_FACTOR_ENABLED"


@dataclass
class _FakeActive:
    base_url: str = "https://api.example.com"
    client_id: str = "client-1"


def _ctx() -> CliContext:
    return CliContext()


def _approved_bearer(token_id: str = "tok-approved") -> CachedToken:
    two_factor = CachedTwoFactorToken(
        id=token_id,
        status="APPROVED",
        iat=int(time.time()),
        exp=int(time.time()) + 3600,
    )
    return CachedToken(
        access_token="access",
        refresh_token="refresh",
        expires_at=time.time() + 3600,
        two_factor=two_factor,
    )


def _pending_bearer() -> CachedToken:
    two_factor = CachedTwoFactorToken(
        id="tok-pending",
        status="PENDING",
        iat=int(time.time()),
        exp=int(time.time()) + 3600,
    )
    return CachedToken(
        access_token="access",
        refresh_token="refresh",
        expires_at=time.time() + 3600,
        two_factor=two_factor,
    )


class TestResolveWithOverride:
    def test_override_returns_callable_with_that_id(self) -> None:
        source = resolve_two_factor_source(_ctx(), override="explicit-id")

        assert source is not None
        assert source("any-bearer") == "explicit-id"

    def test_override_skips_cache_lookup(self) -> None:
        mock_store = mock()
        when(resolver_mod).build_active_store(...).thenReturn(mock_store)
        when(mock_store).load().thenReturn(None)

        resolve_two_factor_source(_ctx(), override="explicit-id")

        from mockito import verify

        verify(mock_store, times=0).load()


class TestResolveFromCache:
    def test_approved_token_returned(self) -> None:
        active = _FakeActive()
        mock_store = mock()
        when(mock_store).load().thenReturn(active)
        when(resolver_mod).build_active_store(...).thenReturn(mock_store)

        mock_cache = mock()
        when(mock_cache).load(...).thenReturn(_approved_bearer("tok-123"))
        when(resolver_mod).build_file_cache(...).thenReturn(mock_cache)

        source = resolve_two_factor_source(_ctx(), override=None)

        assert source is not None
        assert source("bearer") == "tok-123"

    def test_pending_token_raises_pointer(self) -> None:
        active = _FakeActive()
        mock_store = mock()
        when(mock_store).load().thenReturn(active)
        when(resolver_mod).build_active_store(...).thenReturn(mock_store)

        mock_cache = mock()
        when(mock_cache).load(...).thenReturn(_pending_bearer())
        when(resolver_mod).build_file_cache(...).thenReturn(mock_cache)

        with pytest.raises(NotConfiguredError) as exc_info:
            resolve_two_factor_source(_ctx(), override=None)

        assert str(exc_info.value) == TWO_FACTOR_MISSING_POINTER

    def test_no_two_factor_in_cache_raises_pointer(self) -> None:
        active = _FakeActive()
        mock_store = mock()
        when(mock_store).load().thenReturn(active)
        when(resolver_mod).build_active_store(...).thenReturn(mock_store)

        bearer_no_2fa = CachedToken(
            access_token="access",
            refresh_token="refresh",
            expires_at=time.time() + 3600,
            two_factor=None,
        )
        mock_cache = mock()
        when(mock_cache).load(...).thenReturn(bearer_no_2fa)
        when(resolver_mod).build_file_cache(...).thenReturn(mock_cache)

        with pytest.raises(NotConfiguredError) as exc_info:
            resolve_two_factor_source(_ctx(), override=None)

        assert str(exc_info.value) == TWO_FACTOR_MISSING_POINTER

    def test_empty_cache_raises_pointer(self) -> None:
        active = _FakeActive()
        mock_store = mock()
        when(mock_store).load().thenReturn(active)
        when(resolver_mod).build_active_store(...).thenReturn(mock_store)

        mock_cache = mock()
        when(mock_cache).load(...).thenReturn(None)
        when(resolver_mod).build_file_cache(...).thenReturn(mock_cache)

        with pytest.raises(NotConfiguredError) as exc_info:
            resolve_two_factor_source(_ctx(), override=None)

        assert str(exc_info.value) == TWO_FACTOR_MISSING_POINTER

    def test_no_active_account_raises_pointer(self) -> None:
        mock_store = mock()
        when(mock_store).load().thenReturn(None)
        when(resolver_mod).build_active_store(...).thenReturn(mock_store)

        with pytest.raises(NotConfiguredError) as exc_info:
            resolve_two_factor_source(_ctx(), override=None)

        assert str(exc_info.value) == TWO_FACTOR_MISSING_POINTER

    def test_expired_bearer_with_approved_2fa_refreshes_then_returns_id(
        self,
    ) -> None:
        active = _FakeActive()
        mock_store = mock()
        when(mock_store).load().thenReturn(active)
        when(resolver_mod).build_active_store(...).thenReturn(mock_store)

        expired_bearer = CachedToken(
            access_token="access",
            refresh_token="refresh",
            expires_at=time.time() - 3600,
            two_factor=CachedTwoFactorToken(
                id="tok-stale",
                status="APPROVED",
                iat=int(time.time()) - 7200,
                exp=int(time.time()) + 3600,
            ),
        )
        mock_cache = mock()
        when(mock_cache).load(...).thenReturn(expired_bearer)
        when(resolver_mod).build_file_cache(...).thenReturn(mock_cache)
        when(resolver_mod).refresh_bearer(...).thenReturn(expired_bearer)

        source = resolve_two_factor_source(_ctx(), override=None)

        assert source is not None
        assert source("bearer") == "tok-stale"
        verify(resolver_mod).refresh_bearer(...)

    def test_expired_bearer_propagates_refresh_token_expired(self) -> None:
        active = _FakeActive()
        mock_store = mock()
        when(mock_store).load().thenReturn(active)
        when(resolver_mod).build_active_store(...).thenReturn(mock_store)

        expired_bearer = CachedToken(
            access_token="access",
            refresh_token="refresh",
            expires_at=time.time() - 3600,
            two_factor=CachedTwoFactorToken(
                id="tok-stale",
                status="APPROVED",
                iat=int(time.time()) - 7200,
                exp=int(time.time()) + 3600,
            ),
        )
        mock_cache = mock()
        when(mock_cache).load(...).thenReturn(expired_bearer)
        when(resolver_mod).build_file_cache(...).thenReturn(mock_cache)
        when(resolver_mod).refresh_bearer(...).thenRaise(
            SessionInvalidError("refresh token dead", cause=SessionInvalidCause.UNKNOWN)
        )

        with pytest.raises(SessionInvalidError):
            resolve_two_factor_source(_ctx(), override=None)


def _disable_two_factor(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(resolver_mod, _SWITCH, False)  # mockito-allow: module attr


class TestResolveWhenTwoFactorDisabled:
    """The migration switch retires the resolver before it reads any state."""

    def test_returns_no_source_without_touching_the_active_store(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _disable_two_factor(monkeypatch)
        mock_store = mock()
        when(resolver_mod).build_active_store(...).thenReturn(mock_store)
        when(mock_store).load().thenReturn(_FakeActive())

        assert resolve_two_factor_source(_ctx(), override=None) is None

        verify(mock_store, times=0).load()

    def test_returns_no_source_when_no_account_is_active(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _disable_two_factor(monkeypatch)
        mock_store = mock()
        when(resolver_mod).build_active_store(...).thenReturn(mock_store)
        when(mock_store).load().thenReturn(None)

        assert resolve_two_factor_source(_ctx(), override=None) is None

    def test_explicit_override_is_still_honoured(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _disable_two_factor(monkeypatch)

        source = resolve_two_factor_source(_ctx(), override="explicit-id")

        assert source is not None
        assert source("any-bearer") == "explicit-id"
