"""Shared fixtures and helpers for transport tests."""

# Exercises internal transport layer; retains internal imports per public-surface exception rule (see issue #45).

import asyncio
from typing import TypeVar, cast

import httpx
from mockito import mock, when
from pydantic import BaseModel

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
