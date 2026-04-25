"""Marketstate resource — get live market state and crypto pricing."""

import logging

from smartbroker_plus_sdk._models._marketstate import Marketstate as MarketstateModel
from smartbroker_plus_sdk._resources._marketstate_requests import (
    build_get_crypto_prices_request,
)
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)

logger = logging.getLogger(__name__)


class Marketstate:
    """Sync resource for the Marketstate API endpoints."""

    def __init__(self, http: HttpTransport) -> None:
        self._http = http

    def get_crypto_prices(self, isin: str) -> MarketstateModel:
        """Get live market state and pricing data for a crypto instrument.

        Args:
            isin: ISIN identifier for the instrument.

        Returns:
            Current market state including bid/ask and close data.

        Raises:
            ValueError: If isin is empty.
        """
        logger.debug("Getting crypto prices for ISIN %s", isin)
        req = build_get_crypto_prices_request(isin)
        return self._http.request(
            req.method,
            req.path,
            response_model=MarketstateModel,
            query_params=req.query_params,
        )


class AsyncMarketstate:
    """Async resource for the Marketstate API endpoints."""

    def __init__(self, http: AsyncHttpTransport) -> None:
        self._http = http

    async def get_crypto_prices(self, isin: str) -> MarketstateModel:
        """Get live market state and pricing data for a crypto instrument.

        Args:
            isin: ISIN identifier for the instrument.

        Returns:
            Current market state including bid/ask and close data.

        Raises:
            ValueError: If isin is empty.
        """
        logger.debug("Getting crypto prices for ISIN %s", isin)
        req = build_get_crypto_prices_request(isin)
        return await self._http.request(
            req.method,
            req.path,
            response_model=MarketstateModel,
            query_params=req.query_params,
        )
