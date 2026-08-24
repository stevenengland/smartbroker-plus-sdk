"""Tests for opt-in two_factor_source callback on guarded transports."""

import pytest
from mockito import mock, verify, when

from smartbroker_plus_sdk import AsyncTwoFactorClient, TwoFactorClient
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)
from smartbroker_plus_sdk._transport._two_factor_guard import (
    AsyncTwoFactorGuardedHttpTransport,
    AsyncTwoFactorGuardOptions,
    TwoFactorGuardOptions,
    TwoFactorGuardedHttpTransport,
    _TWO_FA_TOKEN_HEADER,
)
from tests.transport.conftest import SampleModel

_BEARER = "bearer-tok"
_SOURCE_TOKEN_ID = "source-2fa-id"
_FALLBACK_TOKEN_ID = "fallback-2fa-id"
_PATH = "/b2b/api/v1/portfolios/P1/orders/create/basic"
_POLL = 1.0
_TIMEOUT = 60.0
_STALE_HEADERS = {"authorization": "Bearer stale", "x-2fa-token": "stale"}


async def _async_bearer() -> str:
    return _BEARER


class TestTwoFactorGuardWithSource:
    def test_calls_source_and_injects_header_when_supplied(self, unstub):
        http = mock(HttpTransport)
        two_fa = mock(TwoFactorClient)
        bearer_calls: list[str] = []

        def my_source(bearer: str) -> str:
            bearer_calls.append(bearer)
            return _SOURCE_TOKEN_ID

        when(http).request(...).thenReturn(SampleModel(name="x", value=1))

        guard = TwoFactorGuardedHttpTransport(
            http=http,
            two_factor=two_fa,
            bearer_source=lambda: _BEARER,
            options=TwoFactorGuardOptions(
                poll_interval=_POLL,
                timeout=_TIMEOUT,
                two_factor_source=my_source,
            ),
        )
        guard.request("POST", _PATH, response_model=SampleModel)

        assert bearer_calls == [_BEARER]
        verify(http).request(
            "POST",
            _PATH,
            response_model=SampleModel,
            json_body=None,
            query_params=None,
            headers={
                "Authorization": f"Bearer {_BEARER}",
                _TWO_FA_TOKEN_HEADER: _SOURCE_TOKEN_ID,
            },
        )

    def test_falls_back_to_acquire_when_source_absent(self, unstub):
        http = mock(HttpTransport)
        two_fa = mock(TwoFactorClient)
        when(two_fa).acquire_approved_token(_BEARER, _POLL, _TIMEOUT).thenReturn(
            _FALLBACK_TOKEN_ID
        )
        when(http).request(...).thenReturn(SampleModel(name="x", value=1))

        guard = TwoFactorGuardedHttpTransport(
            http=http,
            two_factor=two_fa,
            bearer_source=lambda: _BEARER,
            options=TwoFactorGuardOptions(poll_interval=_POLL, timeout=_TIMEOUT),
        )
        guard.request("POST", _PATH, response_model=SampleModel)

        verify(two_fa).acquire_approved_token(_BEARER, _POLL, _TIMEOUT)
        verify(http).request(
            "POST",
            _PATH,
            response_model=SampleModel,
            json_body=None,
            query_params=None,
            headers={
                "Authorization": f"Bearer {_BEARER}",
                _TWO_FA_TOKEN_HEADER: _FALLBACK_TOKEN_ID,
            },
        )

    def test_case_variant_extra_headers_do_not_survive(self, unstub):
        http = mock(HttpTransport)
        two_fa = mock(TwoFactorClient)
        when(http).request(...).thenReturn(SampleModel(name="x", value=1))

        guard = TwoFactorGuardedHttpTransport(
            http=http,
            two_factor=two_fa,
            bearer_source=lambda: _BEARER,
            options=TwoFactorGuardOptions(
                poll_interval=_POLL,
                timeout=_TIMEOUT,
                two_factor_source=lambda _: _SOURCE_TOKEN_ID,
            ),
        )
        guard.request(
            "POST", _PATH, response_model=SampleModel, headers=dict(_STALE_HEADERS)
        )

        verify(http).request(
            "POST",
            _PATH,
            response_model=SampleModel,
            json_body=None,
            query_params=None,
            headers={
                "Authorization": f"Bearer {_BEARER}",
                _TWO_FA_TOKEN_HEADER: _SOURCE_TOKEN_ID,
            },
        )


class TestAsyncTwoFactorGuardWithSource:
    @pytest.mark.asyncio
    async def test_calls_source_and_injects_header_when_supplied(self, unstub):
        http = mock(AsyncHttpTransport)
        two_fa = mock(AsyncTwoFactorClient)
        bearer_calls: list[str] = []

        async def my_source(bearer: str) -> str:
            bearer_calls.append(bearer)
            return _SOURCE_TOKEN_ID

        when(http).request(...).thenReturn(SampleModel(name="x", value=1))

        guard = AsyncTwoFactorGuardedHttpTransport(
            http=http,
            two_factor=two_fa,
            bearer_source=_async_bearer,
            options=AsyncTwoFactorGuardOptions(
                poll_interval=_POLL,
                timeout=_TIMEOUT,
                two_factor_source=my_source,
            ),
        )
        await guard.request("POST", _PATH, response_model=SampleModel)

        assert bearer_calls == [_BEARER]
        verify(http).request(
            "POST",
            _PATH,
            response_model=SampleModel,
            json_body=None,
            query_params=None,
            headers={
                "Authorization": f"Bearer {_BEARER}",
                _TWO_FA_TOKEN_HEADER: _SOURCE_TOKEN_ID,
            },
        )

    @pytest.mark.asyncio
    async def test_falls_back_to_acquire_when_source_absent(self, unstub):
        http = mock(AsyncHttpTransport)
        two_fa = mock(AsyncTwoFactorClient)
        when(two_fa).acquire_approved_token(_BEARER, _POLL, _TIMEOUT).thenReturn(
            _FALLBACK_TOKEN_ID
        )
        when(http).request(...).thenReturn(SampleModel(name="x", value=1))

        guard = AsyncTwoFactorGuardedHttpTransport(
            http=http,
            two_factor=two_fa,
            bearer_source=_async_bearer,
            options=AsyncTwoFactorGuardOptions(poll_interval=_POLL, timeout=_TIMEOUT),
        )
        await guard.request("POST", _PATH, response_model=SampleModel)

        verify(two_fa).acquire_approved_token(_BEARER, _POLL, _TIMEOUT)
        verify(http).request(
            "POST",
            _PATH,
            response_model=SampleModel,
            json_body=None,
            query_params=None,
            headers={
                "Authorization": f"Bearer {_BEARER}",
                _TWO_FA_TOKEN_HEADER: _FALLBACK_TOKEN_ID,
            },
        )

    @pytest.mark.asyncio
    async def test_case_variant_extra_headers_do_not_survive(self, unstub):
        http = mock(AsyncHttpTransport)
        two_fa = mock(AsyncTwoFactorClient)
        when(http).request(...).thenReturn(SampleModel(name="x", value=1))

        async def my_source(bearer: str) -> str:
            return _SOURCE_TOKEN_ID

        guard = AsyncTwoFactorGuardedHttpTransport(
            http=http,
            two_factor=two_fa,
            bearer_source=_async_bearer,
            options=AsyncTwoFactorGuardOptions(
                poll_interval=_POLL,
                timeout=_TIMEOUT,
                two_factor_source=my_source,
            ),
        )
        await guard.request(
            "POST", _PATH, response_model=SampleModel, headers=dict(_STALE_HEADERS)
        )

        verify(http).request(
            "POST",
            _PATH,
            response_model=SampleModel,
            json_body=None,
            query_params=None,
            headers={
                "Authorization": f"Bearer {_BEARER}",
                _TWO_FA_TOKEN_HEADER: _SOURCE_TOKEN_ID,
            },
        )
