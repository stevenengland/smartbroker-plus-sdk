"""Profile resource — retrieve account numbers for the authenticated customer."""

from smartbroker_plus_sdk._models._profile import CustomerProfileAccountNumbers
from smartbroker_plus_sdk._resources._profile_requests import (
    prepare_get_account_numbers,
)
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)


class Profile:
    """Sync resource for the Profile API endpoint."""

    def __init__(self, http: HttpTransport) -> None:
        self._http = http

    def get_account_numbers(self) -> CustomerProfileAccountNumbers:
        """Retrieve account numbers for the authenticated customer.

        Returns:
            Account number identifiers for the customer profile.
        """
        req, model = prepare_get_account_numbers()
        return self._http.request(req.method, req.path, response_model=model)


class AsyncProfile:
    """Async resource for the Profile API endpoint."""

    def __init__(self, http: AsyncHttpTransport) -> None:
        self._http = http

    async def get_account_numbers(self) -> CustomerProfileAccountNumbers:
        """Retrieve account numbers for the authenticated customer.

        Returns:
            Account number identifiers for the customer profile.
        """
        req, model = prepare_get_account_numbers()
        return await self._http.request(req.method, req.path, response_model=model)
