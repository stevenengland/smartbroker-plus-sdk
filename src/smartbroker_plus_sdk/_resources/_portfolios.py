"""Portfolios resource — list all customer portfolios."""

from smartbroker_plus_sdk._models._portfolios import Portfolio
from smartbroker_plus_sdk._resources._portfolios_requests import (
    prepare_get_portfolios,
)
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)


class Portfolios:
    """Sync resource for the Portfolios API endpoint."""

    def __init__(self, http: HttpTransport) -> None:
        self._http = http

    def get_portfolios(self) -> list[Portfolio]:
        """List all portfolios of the authenticated customer.

        Returns:
            List of portfolios with nested account details.
        """
        req, model = prepare_get_portfolios()
        return self._http.request_list(req.method, req.path, response_model=model)


class AsyncPortfolios:
    """Async resource for the Portfolios API endpoint."""

    def __init__(self, http: AsyncHttpTransport) -> None:
        self._http = http

    async def get_portfolios(self) -> list[Portfolio]:
        """List all portfolios of the authenticated customer.

        Returns:
            List of portfolios with nested account details.
        """
        req, model = prepare_get_portfolios()
        return await self._http.request_list(req.method, req.path, response_model=model)
