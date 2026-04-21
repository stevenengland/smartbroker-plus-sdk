"""Marketstate resource — get live market state and crypto pricing."""

import logging

from smartbroker_plus_api._models._marketstate import Marketstate as MarketstateModel
from smartbroker_plus_api._resources._validation import validate_path_segment
from smartbroker_plus_api._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)

logger = logging.getLogger(__name__)

_GET = "GET"
_MARKETSTATE_PATH = "/v1/marketstate"


def _validate_isin(isin: str) -> None:
    validate_path_segment(isin, "isin")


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
        _validate_isin(isin)
        return self._http.request(
            _GET,
            _MARKETSTATE_PATH,
            response_model=MarketstateModel,
            query_params={"isin": isin},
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
        _validate_isin(isin)
        return await self._http.request(
            _GET,
            _MARKETSTATE_PATH,
            response_model=MarketstateModel,
            query_params={"isin": isin},
        )
