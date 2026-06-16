# GENERATED FROM _health_async.py — DO NOT EDIT.
# Run `python tools/unasync.py` to regenerate after editing the source.
"""Health resource — check API availability."""

from smartbroker_plus_sdk._resources._health_requests import prepare_check
from smartbroker_plus_sdk._transport._http_transport import HttpTransport


class Health:
    """Resource for the Health API endpoint."""

    def __init__(self, http: HttpTransport) -> None:
        self._http = http

    def check(self) -> None:
        """Check that the API is reachable and healthy.

        Returns:
            None — the API defines no response body for this endpoint.
        """
        req, _ = prepare_check()
        self._http.request_void(req.method, req.path)
