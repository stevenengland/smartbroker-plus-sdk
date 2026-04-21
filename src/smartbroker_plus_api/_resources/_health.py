"""Health resource — check API availability."""

import logging

from smartbroker_plus_api._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)

logger = logging.getLogger(__name__)

_PATH = "/v1/health"


class Health:
    """Sync resource for the Health API endpoint."""

    def __init__(self, http: HttpTransport) -> None:
        self._http = http

    def check(self) -> None:
        """Check that the API is reachable and healthy.

        Returns:
            None — the API defines no response body for this endpoint.
        """
        logger.debug("Checking API health")
        self._http.request_void("GET", _PATH)


class AsyncHealth:
    """Async resource for the Health API endpoint."""

    def __init__(self, http: AsyncHttpTransport) -> None:
        self._http = http

    async def check(self) -> None:
        """Check that the API is reachable and healthy.

        Returns:
            None — the API defines no response body for this endpoint.
        """
        logger.debug("Checking API health")
        await self._http.request_void("GET", _PATH)
