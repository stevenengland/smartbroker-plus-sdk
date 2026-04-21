"""Portfolios resource — list all customer portfolios."""

import logging

from smartbroker_plus_api._models._portfolios import Portfolio
from smartbroker_plus_api._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)

logger = logging.getLogger(__name__)

_PATH = "/v1/portfolios"


class Portfolios:
    """Sync resource for the Portfolios API endpoint."""

    def __init__(self, http: HttpTransport) -> None:
        self._http = http

    def get_portfolios(self) -> list[Portfolio]:
        """List all portfolios of the authenticated customer.

        Returns:
            List of portfolios with nested account details.
        """
        logger.debug("Listing portfolios")
        return self._http.request_list(
            "GET",
            _PATH,
            response_model=Portfolio,
        )


class AsyncPortfolios:
    """Async resource for the Portfolios API endpoint."""

    def __init__(self, http: AsyncHttpTransport) -> None:
        self._http = http

    async def get_portfolios(self) -> list[Portfolio]:
        """List all portfolios of the authenticated customer.

        Returns:
            List of portfolios with nested account details.
        """
        logger.debug("Listing portfolios")
        return await self._http.request_list(
            "GET",
            _PATH,
            response_model=Portfolio,
        )
