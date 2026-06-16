# GENERATED FROM _profile_async.py — DO NOT EDIT.
# Run `python tools/unasync.py` to regenerate after editing the source.
"""Profile resource — retrieve account numbers for the authenticated customer."""

from smartbroker_plus_sdk._models._profile import CustomerProfileAccountNumbers
from smartbroker_plus_sdk._resources._profile_requests import (
    prepare_get_account_numbers,
)
from smartbroker_plus_sdk._transport._http_transport import HttpTransport


class Profile:
    """Resource for the Profile API endpoint."""

    def __init__(self, http: HttpTransport) -> None:
        self._http = http

    def get_account_numbers(self) -> CustomerProfileAccountNumbers:
        """Retrieve account numbers for the authenticated customer.

        Returns:
            Account number identifiers for the customer profile.
        """
        req, model = prepare_get_account_numbers()
        return self._http.request(req.method, req.path, response_model=model)
