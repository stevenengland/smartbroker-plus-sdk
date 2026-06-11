"""Health resource — check API availability."""

from smartbroker_plus_sdk._resources._health_requests import prepare_check
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)


class Health:
    """Sync resource for the Health API endpoint."""

    def __init__(self, http: HttpTransport) -> None:
        self._http = http

    def check(self) -> None:
        """Check that the API is reachable and healthy.

        Returns:
            None — the API defines no response body for this endpoint.
        """
        req, _ = prepare_check()
        self._http.request_void(req.method, req.path)


class AsyncHealth:
    """Async resource for the Health API endpoint."""

    def __init__(self, http: AsyncHttpTransport) -> None:
        self._http = http

    async def check(self) -> None:
        """Check that the API is reachable and healthy.

        Returns:
            None — the API defines no response body for this endpoint.
        """
        req, _ = prepare_check()
        await self._http.request_void(req.method, req.path)
