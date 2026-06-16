"""Dispatch tests for the Health resource.

Verifies that ``Health`` / ``AsyncHealth`` forward the descriptor produced
by ``build_check_health_request`` to the transport unchanged. Behavior of
the descriptor itself lives in
``tests/resources/test_health_requests.py``.
"""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

from typing import cast

import pytest
from mockito import mock, verify, when

from smartbroker_plus_sdk._resources._health import Health
from smartbroker_plus_sdk._resources._health_async import AsyncHealth
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)


class TestHealthSync:
    """Sync dispatch forwards descriptor fields to ``HttpTransport``."""

    def test_check_forwards_to_transport(self) -> None:
        http = mock(HttpTransport)
        when(http).request_void("GET", "/b2b/api/v1/health").thenReturn(None)

        Health(cast(HttpTransport, http)).check()

        verify(http).request_void("GET", "/b2b/api/v1/health")


@pytest.mark.asyncio
class TestHealthAsync:
    """Async dispatch forwards descriptor fields to ``AsyncHttpTransport``."""

    async def test_check_forwards_to_transport(self) -> None:
        http = mock(AsyncHttpTransport)
        when(http).request_void("GET", "/b2b/api/v1/health").thenReturn(None)

        await AsyncHealth(cast(AsyncHttpTransport, http)).check()

        verify(http).request_void("GET", "/b2b/api/v1/health")
