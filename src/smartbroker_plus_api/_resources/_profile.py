"""Profile resource — retrieve account numbers for the authenticated customer."""

import logging

from smartbroker_plus_api._models._profile import CustomerProfileAccountNumbers
from smartbroker_plus_api._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)

logger = logging.getLogger(__name__)

_PATH = "/v1/profiles/me/account-numbers"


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
        return self._http.request(
            "GET",
            _PATH,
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
        return await self._http.request(
            "GET",
            _PATH,
            response_model=CustomerProfileAccountNumbers,
        )
