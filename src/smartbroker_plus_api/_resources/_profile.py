"""Profile resource — retrieve account numbers for the authenticated customer."""

import logging

from smartbroker_plus_api._models._profile import CustomerProfileAccountNumbers
from smartbroker_plus_api._resources._profile_requests import (
    build_get_account_numbers_request,
)
from smartbroker_plus_api._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)

logger = logging.getLogger(__name__)


class Profile:
    """Sync resource for the Profile API endpoint."""

    def __init__(self, http: HttpTransport) -> None:
        self._http = http

    def get_account_numbers(self) -> CustomerProfileAccountNumbers:
        """Retrieve account numbers for the authenticated customer.

        Returns:
            Account number identifiers for the customer profile.
        """
        logger.debug("Fetching profile account numbers")
        req = build_get_account_numbers_request()
        return self._http.request(
            req.method,
            req.path,
            response_model=CustomerProfileAccountNumbers,
        )


class AsyncProfile:
    """Async resource for the Profile API endpoint."""

    def __init__(self, http: AsyncHttpTransport) -> None:
        self._http = http

    async def get_account_numbers(self) -> CustomerProfileAccountNumbers:
        """Retrieve account numbers for the authenticated customer.

        Returns:
            Account number identifiers for the customer profile.
        """
        logger.debug("Fetching profile account numbers")
        req = build_get_account_numbers_request()
        return await self._http.request(
            req.method,
            req.path,
            response_model=CustomerProfileAccountNumbers,
        )
