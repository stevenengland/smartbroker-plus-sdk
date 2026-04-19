"""Tests for the async retry transport client."""

# Exercises internal transport layer; retains internal imports per public-surface exception rule (see issue #45).

import asyncio

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_api.exceptions import (
    AuthenticationError,
    RetryExhaustedError,
    ServerError,
    ValidationError,
)
from smartbroker_plus_api._transport._http_client import AsyncHttpClient
from tests.transport.conftest import (
    SampleModel as _SampleModel,
    async_future,
    make_async_retry_client,
)


@pytest.mark.asyncio
class TestAsyncPassThrough:
    async def test_successful_request_passes_through(self) -> None:
        inner = mock(AsyncHttpClient)
        expected = _SampleModel(name="ok", value=1)
        when(inner).request(...).thenReturn(async_future(expected))

        client = make_async_retry_client(inner)
        result = await client.request("GET", "/api/items", response_model=_SampleModel)

        assert result is expected

    async def test_list_valued_query_params_pass_through(self) -> None:
        inner = mock(AsyncHttpClient)
        expected = _SampleModel(name="ok", value=1)
        list_params = {"states": ["OPEN", "EXECUTED"]}
        when(inner).request(
            "GET",
            "/api/items",
            response_model=_SampleModel,
            json_body=None,
            query_params=list_params,
            headers=None,
        ).thenReturn(async_future(expected))

        client = make_async_retry_client(inner)
        result = await client.request(
            "GET",
            "/api/items",
            response_model=_SampleModel,
            query_params=list_params,
        )

        assert result is expected
        verify(inner).request(
            "GET",
            "/api/items",
            response_model=_SampleModel,
            json_body=None,
            query_params=list_params,
            headers=None,
        )


@pytest.mark.asyncio
class TestAsyncRetryOnServerError:
    async def test_retries_on_server_error_then_succeeds(self) -> None:
        inner = mock(AsyncHttpClient)
        expected = _SampleModel(name="ok", value=1)
        when(inner).request(...).thenRaise(ServerError("HTTP 503")).thenReturn(
            async_future(expected)
        )
        when(asyncio).sleep(...).thenReturn(async_future(None))

        client = make_async_retry_client(inner)
        result = await client.request("GET", "/api/items", response_model=_SampleModel)

        assert result is expected


@pytest.mark.asyncio
class TestAsyncNoRetryOnClientError:
    async def test_does_not_retry_on_authentication_error(self) -> None:
        inner = mock(AsyncHttpClient)
        when(inner).request(...).thenRaise(AuthenticationError("HTTP 401"))

        client = make_async_retry_client(inner)
        with pytest.raises(AuthenticationError):
            await client.request("GET", "/api/items", response_model=_SampleModel)

        verify(inner, times=1).request(...)

    async def test_does_not_retry_on_validation_error(self) -> None:
        inner = mock(AsyncHttpClient)
        when(inner).request(...).thenRaise(ValidationError("HTTP 400"))

        client = make_async_retry_client(inner)
        with pytest.raises(ValidationError):
            await client.request("POST", "/api/orders", response_model=_SampleModel)

        verify(inner, times=1).request(...)


@pytest.mark.asyncio
class TestAsyncRetryOnConnectionErrors:
    async def test_retries_on_connect_error(self) -> None:
        inner = mock(AsyncHttpClient)
        expected = _SampleModel(name="ok", value=1)
        when(inner).request(...).thenRaise(
            httpx.ConnectError("Connection refused")
        ).thenReturn(async_future(expected))
        when(asyncio).sleep(...).thenReturn(async_future(None))

        client = make_async_retry_client(inner)
        result = await client.request("GET", "/api/items", response_model=_SampleModel)

        assert result is expected

    async def test_retries_on_timeout(self) -> None:
        inner = mock(AsyncHttpClient)
        expected = _SampleModel(name="ok", value=1)
        when(inner).request(...).thenRaise(
            httpx.ReadTimeout("Read timed out")
        ).thenReturn(async_future(expected))
        when(asyncio).sleep(...).thenReturn(async_future(None))

        client = make_async_retry_client(inner)
        result = await client.request("GET", "/api/items", response_model=_SampleModel)

        assert result is expected


@pytest.mark.asyncio
class TestAsyncExponentialBackoff:
    async def test_backoff_delays_increase_exponentially(self) -> None:
        inner = mock(AsyncHttpClient)
        when(inner).request(...).thenRaise(ServerError("HTTP 503")).thenRaise(
            ServerError("HTTP 503")
        ).thenRaise(ServerError("HTTP 503")).thenReturn(
            async_future(_SampleModel(name="ok", value=1))
        )
        when(asyncio).sleep(...).thenReturn(async_future(None))

        client = make_async_retry_client(inner, base_delay=1.0, max_delay=60.0)
        await client.request("GET", "/api/items", response_model=_SampleModel)

        verify(asyncio).sleep(1.0)
        verify(asyncio).sleep(2.0)
        verify(asyncio).sleep(4.0)


@pytest.mark.asyncio
class TestAsyncMaxRetriesExhausted:
    async def test_raises_retry_exhausted_after_max_retries(self) -> None:
        inner = mock(AsyncHttpClient)
        when(inner).request(...).thenRaise(ServerError("HTTP 503"))
        when(asyncio).sleep(...).thenReturn(async_future(None))

        client = make_async_retry_client(inner, max_retries=2)
        with pytest.raises(RetryExhaustedError):
            await client.request("GET", "/api/items", response_model=_SampleModel)

        verify(inner, times=3).request(...)

    async def test_retry_exhausted_wraps_last_exception(self) -> None:
        inner = mock(AsyncHttpClient)
        original = ServerError("HTTP 503")
        when(inner).request(...).thenRaise(original)
        when(asyncio).sleep(...).thenReturn(async_future(None))

        client = make_async_retry_client(inner, max_retries=1)
        with pytest.raises(RetryExhaustedError) as exc_info:
            await client.request("GET", "/api/items", response_model=_SampleModel)

        assert exc_info.value.__cause__ is original
