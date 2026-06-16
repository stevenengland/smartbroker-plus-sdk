"""Dispatch tests for the Portfolios resource.

Verifies that ``Portfolios`` / ``AsyncPortfolios`` forward the
descriptor produced by ``build_get_portfolios_request`` to the
transport unchanged. Behavior of the descriptor itself lives in
``tests/resources/test_portfolios_requests.py``.
"""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

from typing import cast

import pytest
from mockito import mock, verify, when

from smartbroker_plus_sdk import Portfolio
from smartbroker_plus_sdk._resources._portfolios import Portfolios
from smartbroker_plus_sdk._resources._portfolios_async import AsyncPortfolios
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)


class TestPortfoliosSync:
    """Sync dispatch forwards descriptor fields to ``HttpTransport``."""

    def test_get_portfolios_forwards_to_transport(self) -> None:
        http = mock(HttpTransport)
        when(http).request_list(
            "GET", "/b2b/api/v1/portfolios", response_model=Portfolio
        ).thenReturn([])

        result = Portfolios(cast(HttpTransport, http)).get_portfolios()

        assert result == []
        verify(http).request_list(
            "GET", "/b2b/api/v1/portfolios", response_model=Portfolio
        )


@pytest.mark.asyncio
class TestPortfoliosAsync:
    """Async dispatch forwards descriptor fields to ``AsyncHttpTransport``."""

    async def test_get_portfolios_forwards_to_transport(self) -> None:
        http = mock(AsyncHttpTransport)
        when(http).request_list(
            "GET", "/b2b/api/v1/portfolios", response_model=Portfolio
        ).thenReturn([])

        result = await AsyncPortfolios(cast(AsyncHttpTransport, http)).get_portfolios()

        assert result == []
        verify(http).request_list(
            "GET", "/b2b/api/v1/portfolios", response_model=Portfolio
        )
