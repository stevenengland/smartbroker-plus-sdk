"""Tests for TwoFactorGuardedHttpTransport and AsyncTwoFactorGuardedHttpTransport."""

# Exercises internal transport layer; retains internal imports per
# public-surface exception rule (see issue #45).

import itertools
from collections.abc import Awaitable
from typing import Callable, cast

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_sdk import AsyncTwoFactorClient, TwoFactorClient
from smartbroker_plus_sdk._transport._auth_policy import (
    ApiKeyBearerPolicy,
    AsyncApiKeyBearerPolicy,
    AsyncBearerOnlyPolicy,
    BearerOnlyPolicy,
)
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)
from smartbroker_plus_sdk._transport._two_factor_guard import (
    AsyncTwoFactorGuardOptions,
    AsyncTwoFactorGuardedHttpTransport,
    TwoFactorGuardOptions,
    TwoFactorGuardedHttpTransport,
    _TWO_FA_TOKEN_HEADER,
)
from smartbroker_plus_sdk.exceptions import TwoFactorCause, TwoFactorError
from tests.transport.conftest import SampleModel

_BEARER = "bearer-tok"
_TOKEN_ID = "2fa-token-id"
_PATH = "/b2b/api/v1/portfolios/P1/orders/create/basic"
_BODY = {"isin": "DE0001234567"}
_EXTRA_HEADER_KEY = "X-Custom"
_EXTRA_HEADER_VAL = "custom-value"
_POLL = 1.0
_TIMEOUT = 60.0
_SAMPLE_DATA = {"name": "sample", "value": 42}
_PAIRING_MISMATCH = (
    "guarded request sent {0} but X-2FA-TOKEN was minted against bearer {1}"
)


def _rotating_bearer() -> Callable[[], str]:
    """Build a bearer source that yields a fresh value on every resolution.

    Standing in for an OAuth rotation inside the 2FA approval wait: the
    guard's resolution and any later re-resolution disagree, which is what
    lets a test tell a preserved pairing apart from a re-resolved one.
    """
    resolutions = itertools.count()
    return lambda: "token-{0}".format(next(resolutions))


def _async_rotating_bearer() -> Callable[[], Awaitable[str]]:
    """Async counterpart to :func:`_rotating_bearer`."""
    sync_source = _rotating_bearer()

    async def resolve() -> str:
        return sync_source()

    return resolve


def _make_guard(
    http: HttpTransport,
    two_fa: TwoFactorClient,
) -> TwoFactorGuardedHttpTransport:
    return TwoFactorGuardedHttpTransport(
        http=http,
        two_factor=two_fa,
        bearer_source=lambda: _BEARER,
        options=TwoFactorGuardOptions(poll_interval=_POLL, timeout=_TIMEOUT),
    )


async def _async_bearer_source() -> str:
    return _BEARER


def _make_async_guard(
    http: AsyncHttpTransport,
    two_fa: AsyncTwoFactorClient,
) -> AsyncTwoFactorGuardedHttpTransport:
    return AsyncTwoFactorGuardedHttpTransport(
        http=http,
        two_factor=two_fa,
        bearer_source=_async_bearer_source,
        options=AsyncTwoFactorGuardOptions(poll_interval=_POLL, timeout=_TIMEOUT),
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

    def test_request_case_variant_extra_headers_do_not_survive(self, unstub):
        http = mock(HttpTransport)
        two_fa = mock(TwoFactorClient)
        when(two_fa).acquire_approved_token(...).thenReturn(_TOKEN_ID)
        when(http).request(...).thenReturn(SampleModel(name="x", value=1))
        extra = {"authorization": "Bearer stale", "x-2fa-token": "stale"}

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
        when(two_fa).acquire_approved_token(...).thenRaise(
            TwoFactorError("timed out", cause=TwoFactorCause.APPROVAL_TIMEOUT)
        )

        with pytest.raises(TwoFactorError, match="timed out"):
            _make_guard(http, two_fa).request("POST", _PATH, response_model=SampleModel)

    def test_two_factor_error_propagates_from_request_void(self, unstub):
        http = mock(HttpTransport)
        two_fa = mock(TwoFactorClient)
        when(two_fa).acquire_approved_token(...).thenRaise(
            TwoFactorError("rejected", cause=TwoFactorCause.TOKEN_REJECTED)
        )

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

    def test_bearer_only_policy_keeps_the_guards_bearer(self, unstub):
        """The shipping policy must not re-resolve the bearer over the guard's."""
        minted_against: list[str] = []
        sent_headers: dict[str, str] = {}
        rotating_bearer = _rotating_bearer()

        def record_mint(bearer: str, *_ignored: object) -> str:
            minted_against.append(bearer)
            return _TOKEN_ID

        def record_request(*_args: object, **kwargs: object) -> httpx.Response:
            sent_headers.update(cast(dict[str, str], kwargs["headers"]))
            return httpx.Response(
                200, json=_SAMPLE_DATA, request=httpx.Request("POST", _PATH)
            )

        raw_client = cast(httpx.Client, mock(httpx.Client))
        when(raw_client).request(...).thenAnswer(record_request)
        two_fa = mock(TwoFactorClient)
        when(two_fa).acquire_approved_token(...).thenAnswer(record_mint)

        guard = TwoFactorGuardedHttpTransport(
            http=HttpTransport(
                client=raw_client, auth=BearerOnlyPolicy(rotating_bearer)
            ),
            two_factor=two_fa,
            bearer_source=rotating_bearer,
        )
        guard.request("POST", _PATH, response_model=SampleModel, json_body=_BODY)

        assert (
            sent_headers["Authorization"] == f"Bearer {minted_against[0]}"
        ), _PAIRING_MISMATCH.format(sent_headers["Authorization"], minted_against[0])


class TestAsyncTwoFactorGuardedHttpTransport:
    """Tests for the async guarded transport."""

    @pytest.mark.asyncio
    async def test_request_injects_2fa_token(self, unstub):
        http = mock(AsyncHttpTransport)
        two_fa = mock(AsyncTwoFactorClient)
        when(two_fa).acquire_approved_token(_BEARER, _POLL, _TIMEOUT).thenReturn(
            _TOKEN_ID
        )
        when(http).request(...).thenReturn(SampleModel(name="x", value=1))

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
    async def test_request_case_variant_extra_headers_do_not_survive(self, unstub):
        http = mock(AsyncHttpTransport)
        two_fa = mock(AsyncTwoFactorClient)
        when(two_fa).acquire_approved_token(...).thenReturn(_TOKEN_ID)
        when(http).request(...).thenReturn(SampleModel(name="x", value=1))
        extra = {"authorization": "Bearer stale", "x-2fa-token": "stale"}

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
                "Authorization": f"Bearer {_BEARER}",
                _TWO_FA_TOKEN_HEADER: _TOKEN_ID,
            },
        )

    @pytest.mark.asyncio
    async def test_request_extra_headers_merged_token_wins(self, unstub):
        http = mock(AsyncHttpTransport)
        two_fa = mock(AsyncTwoFactorClient)
        when(two_fa).acquire_approved_token(...).thenReturn(_TOKEN_ID)
        when(http).request(...).thenReturn(SampleModel(name="x", value=1))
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
            _TOKEN_ID
        )
        when(http).request_void(...).thenReturn(None)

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
        when(two_fa).acquire_approved_token(...).thenReturn(_TOKEN_ID)
        when(http).request_void(...).thenReturn(None)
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
        when(two_fa).acquire_approved_token(...).thenRaise(
            TwoFactorError("timed out", cause=TwoFactorCause.APPROVAL_TIMEOUT)
        )

        with pytest.raises(TwoFactorError, match="timed out"):
            await _make_async_guard(http, two_fa).request(
                "POST", _PATH, response_model=SampleModel
            )

    @pytest.mark.asyncio
    async def test_two_factor_error_propagates_from_request_void(self, unstub):
        http = mock(AsyncHttpTransport)
        two_fa = mock(AsyncTwoFactorClient)
        when(two_fa).acquire_approved_token(...).thenRaise(
            TwoFactorError("rejected", cause=TwoFactorCause.TOKEN_REJECTED)
        )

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
        when(two_fa).acquire_approved_token(...).thenReturn(_TOKEN_ID)
        when(http).request(...).thenReturn(SampleModel(name="x", value=1))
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
        when(raw_client).request(...).thenReturn(ok)
        two_fa = mock(AsyncTwoFactorClient)
        when(two_fa).acquire_approved_token(...).thenReturn(_TOKEN_ID)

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

    @pytest.mark.asyncio
    async def test_bearer_only_policy_keeps_the_guards_bearer(self, unstub):
        """The shipping async policy must not re-resolve over the guard's bearer."""
        minted_against: list[str] = []
        sent_headers: dict[str, str] = {}
        rotating_bearer = _async_rotating_bearer()

        async def record_mint(bearer: str, *_ignored: object) -> str:
            minted_against.append(bearer)
            return _TOKEN_ID

        async def record_request(*_args: object, **kwargs: object) -> httpx.Response:
            sent_headers.update(cast(dict[str, str], kwargs["headers"]))
            return httpx.Response(
                200, json=_SAMPLE_DATA, request=httpx.Request("POST", _PATH)
            )

        raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw_client).request(...).thenAnswer(record_request)
        two_fa = mock(AsyncTwoFactorClient)
        when(two_fa).acquire_approved_token(...).thenAnswer(record_mint)

        guard = AsyncTwoFactorGuardedHttpTransport(
            http=AsyncHttpTransport(
                client=raw_client, auth=AsyncBearerOnlyPolicy(rotating_bearer)
            ),
            two_factor=two_fa,
            bearer_source=rotating_bearer,
        )
        await guard.request("POST", _PATH, response_model=SampleModel, json_body=_BODY)

        assert (
            sent_headers["Authorization"] == f"Bearer {minted_against[0]}"
        ), _PAIRING_MISMATCH.format(sent_headers["Authorization"], minted_against[0])


class TestTwoFactorGuardDisabled:
    """Tests for the sync guarded transport with the 2FA step switched off."""

    def test_request_sends_no_two_factor_header_and_mints_nothing(self, unstub):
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
                two_factor_enabled=False,
            ),
        )
        guard.request("POST", _PATH, response_model=SampleModel)

        verify(two_fa, times=0).acquire_approved_token(...)
        verify(http).request(
            "POST",
            _PATH,
            response_model=SampleModel,
            json_body=None,
            query_params=None,
            headers={"Authorization": f"Bearer {_BEARER}"},
        )

    def test_request_leaves_an_installed_source_untouched(self, unstub):
        http = mock(HttpTransport)
        two_fa = mock(TwoFactorClient)
        source_calls: list[str] = []
        when(http).request(...).thenReturn(SampleModel(name="x", value=1))

        def my_source(bearer: str) -> str:
            source_calls.append(bearer)
            return _TOKEN_ID

        guard = TwoFactorGuardedHttpTransport(
            http=http,
            two_factor=two_fa,
            bearer_source=lambda: _BEARER,
            options=TwoFactorGuardOptions(
                poll_interval=_POLL,
                timeout=_TIMEOUT,
                two_factor_source=my_source,
                two_factor_enabled=False,
            ),
        )
        guard.request("POST", _PATH, response_model=SampleModel)

        assert source_calls == []
        verify(http).request(
            "POST",
            _PATH,
            response_model=SampleModel,
            json_body=None,
            query_params=None,
            headers={"Authorization": f"Bearer {_BEARER}"},
        )

    def test_request_void_sends_no_two_factor_header(self, unstub):
        http = mock(HttpTransport)
        two_fa = mock(TwoFactorClient)
        when(http).request_void(...).thenReturn(None)

        guard = TwoFactorGuardedHttpTransport(
            http=http,
            two_factor=two_fa,
            bearer_source=lambda: _BEARER,
            options=TwoFactorGuardOptions(
                poll_interval=_POLL,
                timeout=_TIMEOUT,
                two_factor_enabled=False,
            ),
        )
        guard.request_void("DELETE", _PATH)

        verify(two_fa, times=0).acquire_approved_token(...)
        verify(http).request_void(
            "DELETE",
            _PATH,
            headers={"Authorization": f"Bearer {_BEARER}"},
        )


class TestAsyncTwoFactorGuardDisabled:
    """Tests for the async guarded transport with the 2FA step switched off."""

    @pytest.mark.asyncio
    async def test_request_sends_no_two_factor_header_and_mints_nothing(self, unstub):
        http = mock(AsyncHttpTransport)
        two_fa = mock(AsyncTwoFactorClient)
        when(http).request(...).thenReturn(SampleModel(name="x", value=1))

        guard = AsyncTwoFactorGuardedHttpTransport(
            http=http,
            two_factor=two_fa,
            bearer_source=_async_bearer_source,
            options=AsyncTwoFactorGuardOptions(
                poll_interval=_POLL,
                timeout=_TIMEOUT,
                two_factor_enabled=False,
            ),
        )
        await guard.request("POST", _PATH, response_model=SampleModel)

        verify(two_fa, times=0).acquire_approved_token(...)
        verify(http).request(
            "POST",
            _PATH,
            response_model=SampleModel,
            json_body=None,
            query_params=None,
            headers={"Authorization": f"Bearer {_BEARER}"},
        )

    @pytest.mark.asyncio
    async def test_request_leaves_an_installed_source_untouched(self, unstub):
        http = mock(AsyncHttpTransport)
        two_fa = mock(AsyncTwoFactorClient)
        source_calls: list[str] = []
        when(http).request(...).thenReturn(SampleModel(name="x", value=1))

        async def my_source(bearer: str) -> str:
            source_calls.append(bearer)
            return _TOKEN_ID

        guard = AsyncTwoFactorGuardedHttpTransport(
            http=http,
            two_factor=two_fa,
            bearer_source=_async_bearer_source,
            options=AsyncTwoFactorGuardOptions(
                poll_interval=_POLL,
                timeout=_TIMEOUT,
                two_factor_source=my_source,
                two_factor_enabled=False,
            ),
        )
        await guard.request("POST", _PATH, response_model=SampleModel)

        assert source_calls == []
        verify(http).request(
            "POST",
            _PATH,
            response_model=SampleModel,
            json_body=None,
            query_params=None,
            headers={"Authorization": f"Bearer {_BEARER}"},
        )

    @pytest.mark.asyncio
    async def test_request_void_sends_no_two_factor_header(self, unstub):
        http = mock(AsyncHttpTransport)
        two_fa = mock(AsyncTwoFactorClient)
        when(http).request_void(...).thenReturn(None)

        guard = AsyncTwoFactorGuardedHttpTransport(
            http=http,
            two_factor=two_fa,
            bearer_source=_async_bearer_source,
            options=AsyncTwoFactorGuardOptions(
                poll_interval=_POLL,
                timeout=_TIMEOUT,
                two_factor_enabled=False,
            ),
        )
        await guard.request_void("DELETE", _PATH)

        verify(two_fa, times=0).acquire_approved_token(...)
        verify(http).request_void(
            "DELETE",
            _PATH,
            headers={"Authorization": f"Bearer {_BEARER}"},
        )
