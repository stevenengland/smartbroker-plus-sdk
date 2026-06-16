# GENERATED FROM _portfolios_async.py — DO NOT EDIT.
# Run `python tools/unasync.py` to regenerate after editing the source.
"""Portfolios resource — list all customer portfolios."""

from smartbroker_plus_sdk._models._portfolios import Portfolio
from smartbroker_plus_sdk._resources._portfolios_requests import (
    prepare_get_portfolios,
)
from smartbroker_plus_sdk._transport._http_transport import HttpTransport


class Portfolios:
    """Resource for the Portfolios API endpoint."""

    def __init__(self, http: HttpTransport) -> None:
        self._http = http

    def get_portfolios(self) -> list[Portfolio]:
        """List all portfolios of the authenticated customer.

        Returns:
            List of portfolios with nested account details.
        """
        req, model = prepare_get_portfolios()
        return self._http.request_list(req.method, req.path, response_model=model)
