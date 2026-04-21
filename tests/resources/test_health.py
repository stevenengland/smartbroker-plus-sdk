"""Tests for the Health resource."""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

from typing import cast

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_api._resources._health import AsyncHealth, Health
from smartbroker_plus_api._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)
from smartbroker_plus_api._transport._auth_policy import (
    ApiKeyBearerPolicy,
    AsyncApiKeyBearerPolicy,
)
from tests.transport.conftest import async_future


def _make_response() -> httpx.Response:
    return httpx.Response(
        200,
        request=httpx.Request("GET", "http://test/v1/health"),
    )


def _default_headers() -> dict[str, str]:
    return {"Authorization": "Bearer tok", "X-API-KEY": "key"}


class _SyncAdapter:
    def __init__(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(...).thenReturn(_make_response())
        self.resource = Health(
            HttpTransport(client=raw, auth=ApiKeyBearerPolicy("key", "tok"))
        )
        self.raw_client = raw

    async def check(self) -> None:
        self.resource.check()


class _AsyncAdapter:
    def __init__(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(async_future(_make_response()))
        self.resource = AsyncHealth(
            AsyncHttpTransport(client=raw, auth=AsyncApiKeyBearerPolicy("key", "tok")),
        )
        self.raw_client = raw

    async def check(self) -> None:
        await self.resource.check()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "make_adapter",
    [_SyncAdapter, _AsyncAdapter],
    ids=["sync", "async"],
)
class TestHealthResource:
    """Sync and async Health resource calls transport correctly."""

    async def test_check_calls_correct_path(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()
        await adapter.check()

        verify(adapter.raw_client).request(
            "GET",
            "/v1/health",
            headers=_default_headers(),
            json=None,
            params=None,
        )

    async def test_check_returns_none(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()
        await adapter.check()
