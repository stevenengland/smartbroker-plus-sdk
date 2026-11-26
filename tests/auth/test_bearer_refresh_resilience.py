"""Proactive bearer refresh never costs a request the current bearer could serve.

The bearer is refreshed once it is inside the 60-second safety margin. Inside
that window it is still valid, so a refresh that cannot complete for a
transient reason falls back to it, and concurrent callers share one refresh
instead of each spending the same refresh token. An explicit rejection of the
session still propagates.
"""

import asyncio
import logging
import threading
import time
from collections.abc import Callable

import httpx
import pytest

from smartbroker_plus_sdk.exceptions import (
    NetworkError,
    ServerError,
    SessionInvalidError,
)

from .conftest import make_async_oauth_client, make_oauth_client, token_json

_CURRENT = "current_access"
_SDK_LOGGER = "smartbroker_plus_sdk"
_FALLBACK_NOTICE = "using the current bearer until it expires"
_INSIDE_MARGIN = 30
_ALREADY_EXPIRED = -1
_REFRESH_LATENCY = 0.05
_CONCURRENT_CALLERS = 4

_Handler = Callable[[httpx.Request], httpx.Response]


def _unavailable(request: httpx.Request) -> httpx.Response:
    return httpx.Response(503, json={"error": "temporarily_unavailable"})


def _timing_out(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectTimeout("token endpoint timed out", request=request)


def _rejecting(request: httpx.Request) -> httpx.Response:
    return httpx.Response(
        400,
        json={"error": "invalid_grant", "error_description": "Session not active"},
    )


class TestSyncFallsBackToTheCurrentBearer:
    @pytest.mark.parametrize("handler", [_unavailable, _timing_out])
    def test_a_transient_failure_inside_the_margin_keeps_the_bearer(
        self, handler: _Handler, caplog: pytest.LogCaptureFixture
    ) -> None:
        oauth = make_oauth_client(httpx.Client(transport=httpx.MockTransport(handler)))
        oauth.seed_tokens(_CURRENT, "current_refresh", _INSIDE_MARGIN)

        with caplog.at_level(logging.WARNING, logger=_SDK_LOGGER):
            token = oauth.get_valid_access_token()

        assert token == _CURRENT
        assert _FALLBACK_NOTICE in caplog.text

    def test_a_rejected_session_still_propagates(self) -> None:
        oauth = make_oauth_client(
            httpx.Client(transport=httpx.MockTransport(_rejecting))
        )
        oauth.seed_tokens(_CURRENT, "current_refresh", _INSIDE_MARGIN)

        with pytest.raises(SessionInvalidError):
            oauth.get_valid_access_token()

    @pytest.mark.parametrize(
        ("handler", "error"),
        [(_unavailable, ServerError), (_timing_out, NetworkError)],
    )
    def test_an_expired_bearer_is_never_reused(
        self, handler: _Handler, error: type[Exception]
    ) -> None:
        oauth = make_oauth_client(httpx.Client(transport=httpx.MockTransport(handler)))
        oauth.seed_tokens(_CURRENT, "current_refresh", _ALREADY_EXPIRED)

        with pytest.raises(error):
            oauth.get_valid_access_token()


class TestAsyncFallsBackToTheCurrentBearer:
    @pytest.mark.asyncio()
    @pytest.mark.parametrize("handler", [_unavailable, _timing_out])
    async def test_a_transient_failure_inside_the_margin_keeps_the_bearer(
        self, handler: _Handler, caplog: pytest.LogCaptureFixture
    ) -> None:
        oauth = make_async_oauth_client(
            httpx.AsyncClient(transport=httpx.MockTransport(handler))
        )
        oauth.seed_tokens(_CURRENT, "current_refresh", _INSIDE_MARGIN)

        with caplog.at_level(logging.WARNING, logger=_SDK_LOGGER):
            token = await oauth.get_valid_access_token()

        assert token == _CURRENT
        assert _FALLBACK_NOTICE in caplog.text

    @pytest.mark.asyncio()
    async def test_a_rejected_session_still_propagates(self) -> None:
        oauth = make_async_oauth_client(
            httpx.AsyncClient(transport=httpx.MockTransport(_rejecting))
        )
        oauth.seed_tokens(_CURRENT, "current_refresh", _INSIDE_MARGIN)

        with pytest.raises(SessionInvalidError):
            await oauth.get_valid_access_token()

    @pytest.mark.asyncio()
    async def test_an_expired_bearer_is_never_reused(self) -> None:
        oauth = make_async_oauth_client(
            httpx.AsyncClient(transport=httpx.MockTransport(_unavailable))
        )
        oauth.seed_tokens(_CURRENT, "current_refresh", _ALREADY_EXPIRED)

        with pytest.raises(ServerError):
            await oauth.get_valid_access_token()


class TestConcurrentCallersShareOneRefresh:
    def test_sync_threads_post_the_refresh_token_once(self) -> None:
        posts: list[httpx.Request] = []

        def _slow_refresh(request: httpx.Request) -> httpx.Response:
            posts.append(request)
            time.sleep(_REFRESH_LATENCY)
            return httpx.Response(200, json=token_json())

        oauth = make_oauth_client(
            httpx.Client(transport=httpx.MockTransport(_slow_refresh))
        )
        oauth.seed_tokens(_CURRENT, "current_refresh", _INSIDE_MARGIN)
        tokens: list[str] = []

        def _call() -> None:
            tokens.append(oauth.get_valid_access_token())

        callers = [threading.Thread(target=_call) for _ in range(_CONCURRENT_CALLERS)]
        for caller in callers:
            caller.start()
        for caller in callers:
            caller.join()

        assert len(posts) == 1
        assert len(tokens) == _CONCURRENT_CALLERS
        assert set(tokens) == {"new_access"}

    @pytest.mark.asyncio()
    async def test_async_tasks_post_the_refresh_token_once(self) -> None:
        posts: list[httpx.Request] = []

        async def _slow_refresh(request: httpx.Request) -> httpx.Response:
            posts.append(request)
            await asyncio.sleep(_REFRESH_LATENCY)
            return httpx.Response(200, json=token_json())

        oauth = make_async_oauth_client(
            httpx.AsyncClient(transport=httpx.MockTransport(_slow_refresh))
        )
        oauth.seed_tokens(_CURRENT, "current_refresh", _INSIDE_MARGIN)

        tokens = await asyncio.gather(
            *(oauth.get_valid_access_token() for _ in range(_CONCURRENT_CALLERS))
        )

        assert len(posts) == 1
        assert len(tokens) == _CONCURRENT_CALLERS
        assert set(tokens) == {"new_access"}
