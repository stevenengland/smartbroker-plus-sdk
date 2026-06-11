"""Exchange Mapping resource — list exchange mappings."""

from smartbroker_plus_sdk._models._exchange_mapping import ExchangeMappingList
from smartbroker_plus_sdk._resources._exchange_mapping_requests import prepare_list
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)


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
        req, model = prepare_list()
        return self._http.request(req.method, req.path, response_model=model)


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
        req, model = prepare_list()
        return await self._http.request(req.method, req.path, response_model=model)
