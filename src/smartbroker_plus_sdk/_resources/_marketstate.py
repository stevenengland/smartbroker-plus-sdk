# GENERATED FROM _marketstate_async.py — DO NOT EDIT.
# Run `python tools/unasync.py` to regenerate after editing the source.
"""Marketstate resource — get live market state and crypto pricing."""

from smartbroker_plus_sdk._models._marketstate import Marketstate as MarketstateModel
from smartbroker_plus_sdk._resources._marketstate_requests import (
    prepare_get_crypto_prices,
)
from smartbroker_plus_sdk._transport._http_transport import HttpTransport


class Marketstate:
    """Resource for the Marketstate API endpoints."""

    def __init__(self, http: HttpTransport) -> None:
        self._http = http

    def get_crypto_prices(self, isin: str) -> MarketstateModel:
        """Get live market state and pricing data for a crypto instrument.

        The endpoint serves the Baader crypto feed only, despite the
        instrument-neutral ``isin`` the vendor publishes for it. A
        securities ISIN answers with an unhandled server error, which
        the retry runner reports to the caller as
        :class:`~smartbroker_plus_sdk.exceptions.RetryExhaustedError`
        once the retries for that status are spent.

        Args:
            isin: ISIN identifier for the instrument.

        Returns:
            Current market state including bid/ask and close data.

        Raises:
            ValueError: If isin is empty.
        """
        req, model = prepare_get_crypto_prices(isin)
        return self._http.request(
            req.method,
            req.path,
            response_model=model,
            query_params=req.query_params,
        )
