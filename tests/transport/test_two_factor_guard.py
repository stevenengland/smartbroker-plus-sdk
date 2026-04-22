"""Tests for TwoFactorGuardedHttpTransport and AsyncTwoFactorGuardedHttpTransport."""

# Exercises internal transport layer; retains internal imports per
# public-surface exception rule (see issue #45).

from typing import cast

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_api._auth._two_factor import (
    AsyncTwoFactorClient,
    TwoFactorClient,
)
from smartbroker_plus_api._transport._auth_policy import (
    ApiKeyBearerPolicy,
    AsyncApiKeyBearerPolicy,
)
from smartbroker_plus_api._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)
from smartbroker_plus_api._transport._two_factor_guard import (
    AsyncTwoFactorGuardedHttpTransport,
    TwoFactorGuardedHttpTransport,
    _TWO_FA_TOKEN_HEADER,
)
from smartbroker_plus_api.exceptions import TwoFactorError
from tests.transport.conftest import SampleModel, async_future

_BEARER = "bearer-tok"
_TOKEN_ID = "2fa-token-id"
_PATH = "/v1/portfolios/P1/orders/create/basic"
_BODY = {"isin": "DE0001234567"}
_EXTRA_HEADER_KEY = "X-Custom"
_EXTRA_HEADER_VAL = "custom-value"
_POLL = 1.0
_TIMEOUT = 60.0
_SAMPLE_DATA = {"name": "sample", "value": 42}


def _make_guard(
    http: HttpTransport,
    two_fa: TwoFactorClient,
) -> TwoFactorGuardedHttpTransport:
    return TwoFactorGuardedHttpTransport(
        http=http,
        two_factor=two_fa,
        bearer_source=lambda: _BEARER,
        poll_interval=_POLL,
        timeout=_TIMEOUT,
    )


def _make_async_guard(
    http: AsyncHttpTransport,
    two_fa: AsyncTwoFactorClient,
) -> AsyncTwoFactorGuardedHttpTransport:
    return AsyncTwoFactorGuardedHttpTransport(
        http=http,
        two_factor=two_fa,
        bearer_source=lambda: async_future(_BEARER),
        poll_interval=_POLL,
        timeout=_TIMEOUT,
    )


class TestTwoFactorGuardedHttpTransport:
    """Tests for the sync guarded transport."""

    def test_request_injects_2fa_token(self, unstub):
        http = mock(HttpTransport)
        two_fa = mock(TwoFactorClient)
        when(two_fa).acquire_approved_token(_BEARER, _POLL, _TIMEOUT).thenReturn(
            _TOKEN_ID
        )
        when(http).request(...).thenReturn(SampleModel(name="x", value=1))

        _make_guard(http, two_fa).request(
            "POST", _PATH, response_model=SampleModel, json_body=_BODY
        )

        verify(http).request(
            "POST",
            _PATH,
            response_model=SampleModel,
            json_body=_BODY,
            query_params=None,
            headers={
                "Authorization": f"Bearer {_BEARER}",
                _TWO_FA_TOKEN_HEADER: _TOKEN_ID,
            },
        )

    def test_request_extra_headers_merged_token_wins(self, unstub):
        http = mock(HttpTransport)
        two_fa = mock(TwoFactorClient)
        when(two_fa).acquire_approved_token(...).thenReturn(_TOKEN_ID)
        when(http).request(...).thenReturn(SampleModel(name="x", value=1))
        extra = {_EXTRA_HEADER_KEY: _EXTRA_HEADER_VAL, _TWO_FA_TOKEN_HEADER: "stale"}

        _make_guard(http, two_fa).request(
            "POST", _PATH, response_model=SampleModel, headers=extra
        )

        verify(http).request(
            "POST",
            _PATH,
            response_model=SampleModel,
            json_body=None,
            query_params=None,
            headers={
                _EXTRA_HEADER_KEY: _EXTRA_HEADER_VAL,
                "Authorization": f"Bearer {_BEARER}",
                _TWO_FA_TOKEN_HEADER: _TOKEN_ID,
            },
        )

    def test_request_void_injects_2fa_token(self, unstub):
        http = mock(HttpTransport)
        two_fa = mock(TwoFactorClient)
        when(two_fa).acquire_approved_token(_BEARER, _POLL, _TIMEOUT).thenReturn(
            _TOKEN_ID
        )
        when(http).request_void(...).thenReturn(None)

        _make_guard(http, two_fa).request_void("DELETE", _PATH)

        verify(http).request_void(
            "DELETE",
            _PATH,
            headers={
                "Authorization": f"Bearer {_BEARER}",
                _TWO_FA_TOKEN_HEADER: _TOKEN_ID,
            },
        )

    def test_request_void_extra_headers_merged_token_wins(self, unstub):
        http = mock(HttpTransport)
        two_fa = mock(TwoFactorClient)
        when(two_fa).acquire_approved_token(...).thenReturn(_TOKEN_ID)
        when(http).request_void(...).thenReturn(None)
        extra = {_EXTRA_HEADER_KEY: _EXTRA_HEADER_VAL, _TWO_FA_TOKEN_HEADER: "stale"}

        _make_guard(http, two_fa).request_void("DELETE", _PATH, headers=extra)

        verify(http).request_void(
            "DELETE",
            _PATH,
            headers={
                _EXTRA_HEADER_KEY: _EXTRA_HEADER_VAL,
                "Authorization": f"Bearer {_BEARER}",
                _TWO_FA_TOKEN_HEADER: _TOKEN_ID,
            },
        )

    def test_two_factor_error_propagates_from_request(self, unstub):
        http = mock(HttpTransport)
        two_fa = mock(TwoFactorClient)
        when(two_fa).acquire_approved_token(...).thenRaise(TwoFactorError("timed out"))

        with pytest.raises(TwoFactorError, match="timed out"):
            _make_guard(http, two_fa).request("POST", _PATH, response_model=SampleModel)

    def test_two_factor_error_propagates_from_request_void(self, unstub):
        http = mock(HttpTransport)
        two_fa = mock(TwoFactorClient)
        when(two_fa).acquire_approved_token(...).thenRaise(TwoFactorError("rejected"))

        with pytest.raises(TwoFactorError, match="rejected"):
            _make_guard(http, two_fa).request_void("DELETE", _PATH)

    def test_bearer_resolved_fresh_each_call(self, unstub):
        calls: list[str] = []

        def _source() -> str:
            token = f"bearer-{len(calls)}"
            calls.append(token)
            return token

        http = mock(HttpTransport)
        two_fa = mock(TwoFactorClient)
        when(two_fa).acquire_approved_token(...).thenReturn(_TOKEN_ID)
        when(http).request(...).thenReturn(SampleModel(name="x", value=1))
        guard = TwoFactorGuardedHttpTransport(
            http=http, two_factor=two_fa, bearer_source=_source
        )

        guard.request("POST", _PATH, response_model=SampleModel)
        guard.request("POST", _PATH, response_model=SampleModel)

        assert calls == ["bearer-0", "bearer-1"]

    def test_bearer_same_token_used_for_2fa_and_auth_header(self, unstub):
        """Regression: bearer resolved once; Authorization matches 2FA acquisition token."""
        call_count = [0]

        def rotating_bearer() -> str:
            token = f"token-{call_count[0]}"
            call_count[0] += 1
            return token

        ok = httpx.Response(
            200, json=_SAMPLE_DATA, request=httpx.Request("POST", _PATH)
        )
        raw_client = cast(httpx.Client, mock(httpx.Client))
        when(raw_client).request(...).thenReturn(ok)
        two_fa = mock(TwoFactorClient)
        when(two_fa).acquire_approved_token(...).thenReturn(_TOKEN_ID)

        policy = ApiKeyBearerPolicy(api_key="k", bearer_source=rotating_bearer)
        real_http = HttpTransport(client=raw_client, auth=policy)
        guard = TwoFactorGuardedHttpTransport(
            http=real_http, two_factor=two_fa, bearer_source=rotating_bearer
        )

        guard.request("POST", _PATH, response_model=SampleModel, json_body=_BODY)

        assert call_count[0] == 1
        verify(two_fa).acquire_approved_token("token-0", ...)
        verify(raw_client).request(
            "POST",
            _PATH,
            headers={
                "Authorization": "Bearer token-0",
                "X-API-KEY": "k",
                _TWO_FA_TOKEN_HEADER: _TOKEN_ID,
            },
            json=_BODY,
            params=None,
        )


class TestAsyncTwoFactorGuardedHttpTransport:
    """Tests for the async guarded transport."""

    @pytest.mark.asyncio
    async def test_request_injects_2fa_token(self, unstub):
        http = mock(AsyncHttpTransport)
        two_fa = mock(AsyncTwoFactorClient)
        when(two_fa).acquire_approved_token(_BEARER, _POLL, _TIMEOUT).thenReturn(
            async_future(_TOKEN_ID)
        )
        when(http).request(...).thenReturn(async_future(SampleModel(name="x", value=1)))

        await _make_async_guard(http, two_fa).request(
            "POST", _PATH, response_model=SampleModel, json_body=_BODY
        )

        verify(http).request(
            "POST",
            _PATH,
            response_model=SampleModel,
            json_body=_BODY,
            query_params=None,
            headers={
                "Authorization": f"Bearer {_BEARER}",
                _TWO_FA_TOKEN_HEADER: _TOKEN_ID,
            },
        )

    @pytest.mark.asyncio
    async def test_request_extra_headers_merged_token_wins(self, unstub):
        http = mock(AsyncHttpTransport)
        two_fa = mock(AsyncTwoFactorClient)
        when(two_fa).acquire_approved_token(...).thenReturn(async_future(_TOKEN_ID))
        when(http).request(...).thenReturn(async_future(SampleModel(name="x", value=1)))
        extra = {_EXTRA_HEADER_KEY: _EXTRA_HEADER_VAL, _TWO_FA_TOKEN_HEADER: "stale"}

        await _make_async_guard(http, two_fa).request(
            "POST", _PATH, response_model=SampleModel, headers=extra
        )

        verify(http).request(
            "POST",
            _PATH,
            response_model=SampleModel,
            json_body=None,
            query_params=None,
            headers={
                _EXTRA_HEADER_KEY: _EXTRA_HEADER_VAL,
                "Authorization": f"Bearer {_BEARER}",
                _TWO_FA_TOKEN_HEADER: _TOKEN_ID,
            },
        )

    @pytest.mark.asyncio
    async def test_request_void_injects_2fa_token(self, unstub):
        http = mock(AsyncHttpTransport)
        two_fa = mock(AsyncTwoFactorClient)
        when(two_fa).acquire_approved_token(_BEARER, _POLL, _TIMEOUT).thenReturn(
            async_future(_TOKEN_ID)
        )
        when(http).request_void(...).thenReturn(async_future(None))

        await _make_async_guard(http, two_fa).request_void("DELETE", _PATH)

        verify(http).request_void(
            "DELETE",
            _PATH,
            headers={
                "Authorization": f"Bearer {_BEARER}",
                _TWO_FA_TOKEN_HEADER: _TOKEN_ID,
            },
        )

    @pytest.mark.asyncio
    async def test_request_void_extra_headers_merged_token_wins(self, unstub):
        http = mock(AsyncHttpTransport)
        two_fa = mock(AsyncTwoFactorClient)
        when(two_fa).acquire_approved_token(...).thenReturn(async_future(_TOKEN_ID))
        when(http).request_void(...).thenReturn(async_future(None))
        extra = {_EXTRA_HEADER_KEY: _EXTRA_HEADER_VAL, _TWO_FA_TOKEN_HEADER: "stale"}

        await _make_async_guard(http, two_fa).request_void(
            "DELETE", _PATH, headers=extra
        )

        verify(http).request_void(
            "DELETE",
            _PATH,
            headers={
                _EXTRA_HEADER_KEY: _EXTRA_HEADER_VAL,
                "Authorization": f"Bearer {_BEARER}",
                _TWO_FA_TOKEN_HEADER: _TOKEN_ID,
            },
        )

    @pytest.mark.asyncio
    async def test_two_factor_error_propagates_from_request(self, unstub):
        http = mock(AsyncHttpTransport)
        two_fa = mock(AsyncTwoFactorClient)
        when(two_fa).acquire_approved_token(...).thenRaise(TwoFactorError("timed out"))

        with pytest.raises(TwoFactorError, match="timed out"):
            await _make_async_guard(http, two_fa).request(
                "POST", _PATH, response_model=SampleModel
            )

    @pytest.mark.asyncio
    async def test_two_factor_error_propagates_from_request_void(self, unstub):
        http = mock(AsyncHttpTransport)
        two_fa = mock(AsyncTwoFactorClient)
        when(two_fa).acquire_approved_token(...).thenRaise(TwoFactorError("rejected"))

        with pytest.raises(TwoFactorError, match="rejected"):
            await _make_async_guard(http, two_fa).request_void("DELETE", _PATH)

    @pytest.mark.asyncio
    async def test_bearer_resolved_fresh_each_call(self, unstub):
        calls: list[str] = []

        async def _source() -> str:
            token = f"bearer-{len(calls)}"
            calls.append(token)
            return token

        http = mock(AsyncHttpTransport)
        two_fa = mock(AsyncTwoFactorClient)
        when(two_fa).acquire_approved_token(...).thenReturn(async_future(_TOKEN_ID))
        when(http).request(...).thenReturn(async_future(SampleModel(name="x", value=1)))
        guard = AsyncTwoFactorGuardedHttpTransport(
            http=http, two_factor=two_fa, bearer_source=_source
        )

        await guard.request("POST", _PATH, response_model=SampleModel)
        await guard.request("POST", _PATH, response_model=SampleModel)

        assert calls == ["bearer-0", "bearer-1"]

    @pytest.mark.asyncio
    async def test_bearer_same_token_used_for_2fa_and_auth_header(self, unstub):
        """Regression: bearer resolved once; Authorization matches 2FA acquisition token."""
        call_count = [0]

        async def rotating_bearer() -> str:
            token = f"token-{call_count[0]}"
            call_count[0] += 1
            return token

        ok = httpx.Response(
            200, json=_SAMPLE_DATA, request=httpx.Request("POST", _PATH)
        )
        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw_client).request(...).thenReturn(async_future(ok))
        two_fa = mock(AsyncTwoFactorClient)
        when(two_fa).acquire_approved_token(...).thenReturn(async_future(_TOKEN_ID))

        policy = AsyncApiKeyBearerPolicy(api_key="k", bearer_source=rotating_bearer)
        real_http = AsyncHttpTransport(client=raw_client, auth=policy)
        guard = AsyncTwoFactorGuardedHttpTransport(
            http=real_http, two_factor=two_fa, bearer_source=rotating_bearer
        )

        await guard.request("POST", _PATH, response_model=SampleModel, json_body=_BODY)

        assert call_count[0] == 1
        verify(two_fa).acquire_approved_token("token-0", ...)
        verify(raw_client).request(
            "POST",
            _PATH,
            headers={
                "Authorization": "Bearer token-0",
                "X-API-KEY": "k",
                _TWO_FA_TOKEN_HEADER: _TOKEN_ID,
            },
            json=_BODY,
            params=None,
        )
