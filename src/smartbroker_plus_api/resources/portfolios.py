"""Portfolios resource — list all customer portfolios."""

from smartbroker_plus_api.models.portfolios import Portfolio
from smartbroker_plus_api.transport.http_client import AsyncHttpClient, HttpClient

_PATH = "/v1/portfolios"


class Portfolios:
    """Sync resource for the Portfolios API endpoint."""

    def __init__(self, http: HttpClient) -> None:
        self._http = http

    def get_portfolios(self) -> list[Portfolio]:
        """List all portfolios of the authenticated customer.

        Returns:
            List of portfolios with nested account details.
        """
        return self._http.request_list(
            "GET",
            _PATH,
            response_model=Portfolio,
        )


class AsyncPortfolios:
    """Async resource for the Portfolios API endpoint."""

    def __init__(self, http: AsyncHttpClient) -> None:
        self._http = http

    async def get_portfolios(self) -> list[Portfolio]:
        """List all portfolios of the authenticated customer.

        Returns:
            List of portfolios with nested account details.
        """
        return await self._http.request_list(
            "GET",
            _PATH,
            response_model=Portfolio,
        )
