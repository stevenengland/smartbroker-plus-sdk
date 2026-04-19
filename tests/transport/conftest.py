"""Shared fixtures and helpers for transport tests."""

# Exercises internal transport layer; retains internal imports per public-surface exception rule (see issue #45).

import asyncio
from typing import TypeVar, cast

import httpx
from mockito import mock, when
from pydantic import BaseModel

from smartbroker_plus_api._transport._http_client import AsyncHttpClient, HttpClient
from smartbroker_plus_api._transport._retry import (
    AsyncRetryHttpClient,
    RetryHttpClient,
    RetryPolicy,
)

ResultT = TypeVar("ResultT")


class SampleModel(BaseModel):
    name: str
    value: int


def async_future(result: ResultT) -> "asyncio.Future[ResultT]":
    """Wrap a value in a resolved asyncio.Future."""
    future: asyncio.Future[ResultT] = asyncio.Future()
    future.set_result(result)
    return future


def mock_async_client(response: httpx.Response) -> httpx.AsyncClient:
    """Create a mocked AsyncClient that returns the given response."""
    raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
    when(raw_client).request(...).thenReturn(async_future(response))
    return raw_client


def make_retry_client(
    inner: HttpClient,
    max_retries: int = 3,
    base_delay: float = 1.0,
    max_delay: float = 60.0,
) -> RetryHttpClient:
    """Create a RetryHttpClient with the given policy parameters."""
    policy = RetryPolicy(
        max_retries=max_retries,
        base_delay=base_delay,
        max_delay=max_delay,
    )
    return RetryHttpClient(client=inner, policy=policy)


def make_async_retry_client(
    inner: AsyncHttpClient,
    max_retries: int = 3,
    base_delay: float = 1.0,
    max_delay: float = 60.0,
) -> AsyncRetryHttpClient:
    """Create an AsyncRetryHttpClient with the given policy parameters."""
    policy = RetryPolicy(
        max_retries=max_retries,
        base_delay=base_delay,
        max_delay=max_delay,
    )
    return AsyncRetryHttpClient(client=inner, policy=policy)
