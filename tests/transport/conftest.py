"""Shared fixtures and helpers for transport tests."""

# Exercises internal transport layer; retains internal imports per public-surface exception rule (see issue #45).

from typing import cast

import httpx
from mockito import mock, when
from pydantic import BaseModel


class SampleModel(BaseModel):
    name: str
    value: int


def mock_async_client(response: httpx.Response) -> httpx.AsyncClient:
    """Create a mocked AsyncClient that returns the given response."""
    raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
    when(raw_client).request(...).thenReturn(response)
    return raw_client
