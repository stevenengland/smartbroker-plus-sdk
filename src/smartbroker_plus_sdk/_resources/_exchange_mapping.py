"""Exchange Mapping resource — list exchange mappings."""

import logging

from smartbroker_plus_sdk._models._exchange_mapping import ExchangeMappingList
from smartbroker_plus_sdk._resources._exchange_mapping_requests import (
    build_list_request,
)
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)

logger = logging.getLogger(__name__)


class ExchangeMappingResource:
    """Sync resource for the Exchange Mapping API endpoint."""

    def __init__(self, http: HttpTransport) -> None:
        self._http = http

    def list(self) -> ExchangeMappingList:
        """Retrieve all exchange mappings.

        Returns:
            Typed list of exchange mapping entries.

        Raises:
            SmartbrokerApiError: On HTTP error responses.
        """
        logger.debug("Listing exchange mappings")
        req = build_list_request()
        return self._http.request(
            req.method, req.path, response_model=ExchangeMappingList
        )


class AsyncExchangeMappingResource:
    """Async resource for the Exchange Mapping API endpoint."""

    def __init__(self, http: AsyncHttpTransport) -> None:
        self._http = http

    async def list(self) -> ExchangeMappingList:
        """Retrieve all exchange mappings.

        Returns:
            Typed list of exchange mapping entries.

        Raises:
            SmartbrokerApiError: On HTTP error responses.
        """
        logger.debug("Listing exchange mappings")
        req = build_list_request()
        return await self._http.request(
            req.method, req.path, response_model=ExchangeMappingList
        )
