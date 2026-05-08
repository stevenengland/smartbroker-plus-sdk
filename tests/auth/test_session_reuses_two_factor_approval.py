"""Behavior test for US1: a CLI session reuses one 2FA approval.

Composition test wiring a real :class:`TwoFactorTokenSource` into a
real :class:`TwoFactorGuardedHttpTransport`. The source-side and
transport-side units have their own focused tests; this file is the
single place that asserts the *headline promise* of PRD #207 — that
two guarded requests in one session produce at most one
``TwoFactorClient.create_token`` call.
"""

import time

from mockito import mock, verify, verifyZeroInteractions, when

from smartbroker_plus_sdk import FileTokenCache
from smartbroker_plus_sdk._auth._token_cache._cached_token import (
    CachedToken,
    CachedTwoFactorToken,
)
from smartbroker_plus_sdk._auth._two_factor import TwoFactorClient
from smartbroker_plus_sdk._auth._two_factor_token_source import TwoFactorTokenSource
from smartbroker_plus_sdk._models._auth import Token, TokenStatus
from smartbroker_plus_sdk._transport._http_transport import HttpTransport
from smartbroker_plus_sdk._transport._two_factor_guard import (
    TwoFactorGuardOptions,
    TwoFactorGuardedHttpTransport,
)
from tests.transport.conftest import SampleModel

_BEARER = "bearer-tok"
_CACHE_KEY = "session-test"
_PATH = "/b2b/api/v1/portfolios/P1/orders/cancel"


def _seed_cache_with_approved_token(
    cache: FileTokenCache,
    *,
    token_id: str,
    exp_offset: float = 3600,
) -> None:
    cache.save(
        _CACHE_KEY,
        CachedToken(
            access_token="at",
            refresh_token="rt",
            expires_at=time.time() + 3600,
            two_factor=CachedTwoFactorToken(
                id=token_id,
                status=TokenStatus.APPROVED.value,
                iat=int(time.time()),
                exp=int(time.time() + exp_offset),
            ),
        ),
    )


def _build_guard_with_source(
    cache: FileTokenCache,
    two_fa_client: TwoFactorClient,
    inner_http: HttpTransport,
    inner_two_factor: TwoFactorClient,
) -> TwoFactorGuardedHttpTransport:
    source = TwoFactorTokenSource(two_fa_client, cache, _CACHE_KEY)
    return TwoFactorGuardedHttpTransport(
        http=inner_http,
        two_factor=inner_two_factor,
        bearer_source=lambda: _BEARER,
        options=TwoFactorGuardOptions(two_factor_source=source.get),
    )


class TestSessionReusesTwoFactorApproval:
    def test_cached_approved_token_skips_mint_across_two_calls(self, tmp_path):
        cache = FileTokenCache(tmp_path)
        _seed_cache_with_approved_token(cache, token_id="cached-id")

        two_fa = mock(TwoFactorClient)
        http = mock(HttpTransport)
        when(http).request(...).thenReturn(SampleModel(name="x", value=1))

        guard = _build_guard_with_source(cache, two_fa, http, two_fa)
        guard.request("POST", _PATH, response_model=SampleModel)
        guard.request("POST", _PATH, response_model=SampleModel)

        verifyZeroInteractions(two_fa)

    def test_first_guarded_call_mints_second_call_hits_cache(self, tmp_path):
        cache = FileTokenCache(tmp_path)
        cache.save(
            _CACHE_KEY,
            CachedToken(
                access_token="at",
                refresh_token="rt",
                expires_at=time.time() + 3600,
            ),
        )

        minted = Token(
            id="minted-id",
            status=TokenStatus.APPROVED,
            iat=int(time.time()),
            exp=int(time.time() + 3600),
        )
        two_fa = mock(TwoFactorClient)
        when(two_fa).create_token(_BEARER).thenReturn(minted)
        when(two_fa).get_token_status("minted-id", _BEARER).thenReturn(
            TokenStatus.APPROVED
        )

        http = mock(HttpTransport)
        when(http).request(...).thenReturn(SampleModel(name="x", value=1))

        guard = _build_guard_with_source(cache, two_fa, http, two_fa)
        guard.request("POST", _PATH, response_model=SampleModel)
        guard.request("POST", _PATH, response_model=SampleModel)

        verify(two_fa, times=1).create_token(_BEARER)
