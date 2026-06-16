"""Dispatch tests for the Marketstate resource.

Verifies that ``Marketstate`` / ``AsyncMarketstate`` forward the
descriptor produced by ``build_get_crypto_prices_request`` to the
transport unchanged. Behavior of the descriptor itself (including ISIN
validation) lives in ``tests/resources/test_marketstate_requests.py``.
"""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

from typing import cast

import pytest
from mockito import mock, verify, when

from smartbroker_plus_sdk import Marketstate as MarketstateModel
from smartbroker_plus_sdk._resources._marketstate import Marketstate
from smartbroker_plus_sdk._resources._marketstate_async import AsyncMarketstate
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)


def _marketstate_model() -> MarketstateModel:
    return MarketstateModel.model_validate(
        {
            "isin": "DE000A0KRJS4",
            "sourceId": "src-1",
            "currency": "EUR",
            "quotationType": "REALTIME",
            "quality": "GOOD",
            "bid": {
                "value": 45678.9,
                "quantity": 0.5,
                "datetime": "2024-04-15T12:00:01Z",
            },
            "ask": {
                "value": 45679.0,
                "quantity": 0.5,
                "datetime": "2024-04-15T12:00:01Z",
            },
        }
    )


class TestMarketstateSync:
    """Sync dispatch forwards descriptor fields to ``HttpTransport``."""

    def test_get_crypto_prices_forwards_to_transport(self) -> None:
        http = mock(HttpTransport)
        expected = _marketstate_model()
        when(http).request(
            "GET",
            "/b2b/api/v1/marketstate",
            response_model=MarketstateModel,
            query_params={"isin": "DE000A0KRJS4"},
        ).thenReturn(expected)

        result = Marketstate(cast(HttpTransport, http)).get_crypto_prices(
            "DE000A0KRJS4"
        )

        assert result is expected
        verify(http).request(
            "GET",
            "/b2b/api/v1/marketstate",
            response_model=MarketstateModel,
            query_params={"isin": "DE000A0KRJS4"},
        )


@pytest.mark.asyncio
class TestMarketstateAsync:
    """Async dispatch forwards descriptor fields to ``AsyncHttpTransport``."""

    async def test_get_crypto_prices_forwards_to_transport(self) -> None:
        http = mock(AsyncHttpTransport)
        expected = _marketstate_model()
        when(http).request(
            "GET",
            "/b2b/api/v1/marketstate",
            response_model=MarketstateModel,
            query_params={"isin": "DE000A0KRJS4"},
        ).thenReturn(expected)

        result = await AsyncMarketstate(
            cast(AsyncHttpTransport, http)
        ).get_crypto_prices("DE000A0KRJS4")

        assert result is expected
        verify(http).request(
            "GET",
            "/b2b/api/v1/marketstate",
            response_model=MarketstateModel,
            query_params={"isin": "DE000A0KRJS4"},
        )
