"""Tests for the shared bearer-refresh helper."""

import logging
import time
from typing import Optional, cast

import pytest
from mockito import mock, verify, when

import smartbroker_plus_sdk._cli._refresh_bearer as refresh_mod
from smartbroker_plus_sdk._auth._token_cache._cached_token import (
    CachedToken,
    CachedTwoFactorToken,
)
from smartbroker_plus_sdk._cli._account_resolver import ResolvedAccount, cache_key_for
from smartbroker_plus_sdk._cli._context import CliContext
from smartbroker_plus_sdk._cli._refresh_bearer import refresh_bearer
from smartbroker_plus_sdk._client import SmartbrokerClient
from smartbroker_plus_sdk._models._auth import TokenResponse
from smartbroker_plus_sdk.exceptions import RefreshTokenExpiredError


def _ctx() -> CliContext:
    return CliContext()


def _account() -> ResolvedAccount:
    return ResolvedAccount(base_url="https://api.example.com", client_id="client-1")


def _expired_cached(
    two_factor: Optional[CachedTwoFactorToken] = None,
) -> CachedToken:
    return CachedToken(
        access_token="old-access",
        refresh_token="old-refresh",
        expires_at=time.time() - 3600,
        client_secret="cli-secret",
        two_factor=two_factor,
    )


def _token_response() -> TokenResponse:
    return TokenResponse(
        access_token="new-access",
        refresh_token="new-refresh",
        expires_in=3600,
        token_type="Bearer",
    )


class TestRefreshBearer:
    def test_preserves_two_factor_verbatim(self) -> None:
        two_factor = CachedTwoFactorToken(
            id="tok-123",
            status="APPROVED",
            iat=int(time.time()) - 60,
            exp=int(time.time()) + 3600,
        )
        cached = _expired_cached(two_factor)
        client = mock(SmartbrokerClient)
        when(client).set_credentials(...).thenReturn(None)
        when(client).refresh_access_token().thenReturn(_token_response())
        when(refresh_mod).make_client_no_auth(...).thenReturn(client)
        cache = mock()
        when(cache).save(...).thenReturn(None)

        refreshed = refresh_bearer(_ctx(), _account(), cached, cache)

        assert refreshed.two_factor is two_factor
        assert refreshed.access_token == "new-access"

    def test_persists_under_same_cache_key(self) -> None:
        account = _account()
        cached = _expired_cached()
        client = mock(SmartbrokerClient)
        when(client).set_credentials(...).thenReturn(None)
        when(client).refresh_access_token().thenReturn(_token_response())
        when(refresh_mod).make_client_no_auth(...).thenReturn(client)
        cache = mock()
        when(cache).save(...).thenReturn(None)

        refreshed = refresh_bearer(_ctx(), account, cached, cache)

        verify(cache).save(cache_key_for(account), refreshed)

    def test_raises_on_refresh_token_rejection(self) -> None:
        cached = _expired_cached()
        client = mock(SmartbrokerClient)
        when(client).set_credentials(...).thenReturn(None)
        when(client).refresh_access_token().thenRaise(
            RefreshTokenExpiredError("invalid_grant")
        )
        when(refresh_mod).make_client_no_auth(...).thenReturn(client)
        cache = mock()

        with pytest.raises(RefreshTokenExpiredError):
            refresh_bearer(_ctx(), _account(), cached, cache)

    def test_context_client_secret_takes_precedence_over_cache(self) -> None:
        cached = CachedToken(
            access_token="old-access",
            refresh_token="old-refresh",
            expires_at=time.time() - 3600,
            client_secret=None,
            two_factor=None,
        )
        ctx = CliContext(client_secret="ctx-secret")
        client = mock(SmartbrokerClient)
        when(client).set_credentials(...).thenReturn(None)
        when(client).refresh_access_token().thenReturn(_token_response())
        seen: dict[str, object] = {}

        def _capture(
            refresh_ctx: CliContext, _acct: ResolvedAccount
        ) -> SmartbrokerClient:
            seen["client_secret"] = refresh_ctx.client_secret
            return cast(SmartbrokerClient, client)

        when(refresh_mod).make_client_no_auth(...).thenAnswer(_capture)
        cache = mock()
        when(cache).save(...).thenReturn(None)

        refresh_bearer(ctx, _account(), cached, cache)

        assert seen["client_secret"] == "ctx-secret"

    def test_cache_client_secret_used_when_context_has_none(self) -> None:
        cached = _expired_cached()
        ctx = CliContext()
        client = mock(SmartbrokerClient)
        when(client).set_credentials(...).thenReturn(None)
        when(client).refresh_access_token().thenReturn(_token_response())
        seen: dict[str, object] = {}

        def _capture(
            refresh_ctx: CliContext, _acct: ResolvedAccount
        ) -> SmartbrokerClient:
            seen["client_secret"] = refresh_ctx.client_secret
            return cast(SmartbrokerClient, client)

        when(refresh_mod).make_client_no_auth(...).thenAnswer(_capture)
        cache = mock()
        when(cache).save(...).thenReturn(None)

        refresh_bearer(ctx, _account(), cached, cache)

        assert seen["client_secret"] == "cli-secret"

    def test_emits_debug_log_on_success(self, caplog: pytest.LogCaptureFixture) -> None:
        cached = _expired_cached()
        client = mock(SmartbrokerClient)
        when(client).set_credentials(...).thenReturn(None)
        when(client).refresh_access_token().thenReturn(_token_response())
        when(refresh_mod).make_client_no_auth(...).thenReturn(client)
        cache = mock()
        when(cache).save(...).thenReturn(None)

        with caplog.at_level(
            logging.DEBUG, logger="smartbroker_plus_sdk._cli._refresh_bearer"
        ):
            refresh_bearer(_ctx(), _account(), cached, cache)

        assert any("refreshed bearer" in record.message for record in caplog.records)
