"""Lifecycle of the SDK clients: which HTTP client they close, and when."""

from typing import Any

import httpx
import pytest
from mockito import mock, spy2, verify

from smartbroker_plus_sdk import AsyncSmartbrokerClient, SmartbrokerClient

BASE_URL = "https://api.example.com"
TOKEN_URL = "https://auth.example.com/realms/test/protocol/openid-connect/token"
CLIENT_ID = "test-client-id"


def _sync_client(**kwargs: Any) -> SmartbrokerClient:
    return SmartbrokerClient(
        base_url=BASE_URL, token_url=TOKEN_URL, client_id=CLIENT_ID, **kwargs
    )


def _async_client(**kwargs: Any) -> AsyncSmartbrokerClient:
    return AsyncSmartbrokerClient(
        base_url=BASE_URL, token_url=TOKEN_URL, client_id=CLIENT_ID, **kwargs
    )


class TestSyncClientLifecycle:
    def test_close_closes_the_client_it_built_exactly_once(self) -> None:
        # given
        spy2(httpx.Client.close)
        client = _sync_client()

        # when
        client.close()
        client.close()

        # then
        verify(httpx.Client, times=1).close()

    def test_close_leaves_an_injected_client_open(self) -> None:
        # given
        injected = mock(httpx.Client)
        client = _sync_client(httpx_client=injected)

        # when
        client.close()

        # then
        verify(injected, times=0).close()

    def test_with_block_yields_the_client_and_closes_on_exit(self) -> None:
        # given
        spy2(httpx.Client.close)

        # when
        with _sync_client() as client:
            assert isinstance(client, SmartbrokerClient)
            verify(httpx.Client, times=0).close()

        # then
        verify(httpx.Client, times=1).close()

    def test_with_block_closes_and_propagates_an_exception(self) -> None:
        # given
        spy2(httpx.Client.close)

        # when / then
        with pytest.raises(ValueError, match="boom"):
            with _sync_client():
                raise ValueError("boom")
        verify(httpx.Client, times=1).close()


@pytest.mark.asyncio
class TestAsyncClientLifecycle:
    async def test_aclose_closes_the_client_it_built_exactly_once(self) -> None:
        # given
        spy2(httpx.AsyncClient.aclose)
        client = _async_client()

        # when
        await client.aclose()
        await client.aclose()

        # then
        verify(httpx.AsyncClient, times=1).aclose()

    async def test_aclose_leaves_an_injected_client_open(self) -> None:
        # given
        injected = mock(httpx.AsyncClient)
        client = _async_client(httpx_client=injected)

        # when
        await client.aclose()

        # then
        verify(injected, times=0).aclose()

    async def test_async_with_yields_the_client_and_closes_on_exit(self) -> None:
        # given
        spy2(httpx.AsyncClient.aclose)

        # when
        async with _async_client() as client:
            assert isinstance(client, AsyncSmartbrokerClient)
            verify(httpx.AsyncClient, times=0).aclose()

        # then
        verify(httpx.AsyncClient, times=1).aclose()

    async def test_async_with_closes_and_propagates_an_exception(self) -> None:
        # given
        spy2(httpx.AsyncClient.aclose)

        # when / then
        with pytest.raises(ValueError, match="boom"):
            async with _async_client():
                raise ValueError("boom")
        verify(httpx.AsyncClient, times=1).aclose()
