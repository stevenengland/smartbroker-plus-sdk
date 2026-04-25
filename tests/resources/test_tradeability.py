"""Dispatch tests for the Tradeability resource.

Verifies that ``Tradeability`` / ``AsyncTradeability`` forward the
descriptor produced by ``build_check_tradeability_request`` to the
transport unchanged. Path-shape, query-shape, version-resolution, and
path-segment validation live in
``tests/resources/test_tradeability_requests.py``.
"""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

from typing import cast

import pytest
from mockito import mock, verify, when

from smartbroker_plus_sdk import Tradeability as TradeabilityModel
from smartbroker_plus_sdk._resources._tradeability import (
    AsyncTradeability,
    Tradeability,
)
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)
from tests.transport.conftest import async_future


def _tradeability_model() -> TradeabilityModel:
    return TradeabilityModel.model_validate(
        {
            "tradeable": True,
            "buy": {
                "authorized": True,
                "tradeable": True,
                "assetDetails": {
                    "name": "Nvidia Corp.",
                    "isin": "US67066G1040",
                    "quotation": "UNIT",
                    "instrumentType": "SHARE",
                    "isPriipNecessary": False,
                    "isKidAvailable": True,
                },
                "riskHints": [],
                "exchanges": [
                    {
                        "shortCode": "NAD",
                        "displayName": "NASDAQ",
                        "currencyShortCode": "USD",
                        "models": ["MARKET", "LIMIT"],
                        "validityTypes": ["GOOD_FOR_THE_DAY"],
                    }
                ],
                "authorizedReasons": [],
                "tradeableReasons": [],
            },
            "sell": None,
        }
    )


_PATH = "/v2/portfolios/P-1/tradeability/US67066G1040"


class TestTradeabilitySync:
    """Sync dispatch forwards descriptor fields to ``HttpTransport``."""

    def test_check_tradeability_forwards_to_transport(self) -> None:
        http = mock(HttpTransport)
        expected = _tradeability_model()
        when(http).request(
            "GET",
            _PATH,
            response_model=TradeabilityModel,
            query_params=None,
        ).thenReturn(expected)

        result = Tradeability(cast(HttpTransport, http)).check_tradeability(
            "P-1", "US67066G1040"
        )

        assert result is expected
        verify(http).request(
            "GET",
            _PATH,
            response_model=TradeabilityModel,
            query_params=None,
        )


@pytest.mark.asyncio
class TestTradeabilityAsync:
    """Async dispatch forwards descriptor fields to ``AsyncHttpTransport``."""

    async def test_check_tradeability_forwards_to_transport(self) -> None:
        http = mock(AsyncHttpTransport)
        expected = _tradeability_model()
        when(http).request(
            "GET",
            _PATH,
            response_model=TradeabilityModel,
            query_params=None,
        ).thenReturn(async_future(expected))

        result = await AsyncTradeability(
            cast(AsyncHttpTransport, http)
        ).check_tradeability("P-1", "US67066G1040")

        assert result is expected
        verify(http).request(
            "GET",
            _PATH,
            response_model=TradeabilityModel,
            query_params=None,
        )
