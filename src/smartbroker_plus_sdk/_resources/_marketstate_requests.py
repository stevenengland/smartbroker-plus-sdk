"""Sync-pure request helpers for the Marketstate resource.

All functions are pure: no I/O, no httpx, no side effects. Path-segment
validation runs here so invalid input fails fast without touching the
transport.

See ``_portfolios_requests.py`` for the full pattern-setter conventions
(issue #77 / PRD #65).
"""

from smartbroker_plus_sdk._resources._b2b_base import _B2B_BASE_PATH
from smartbroker_plus_sdk._resources._request import ResourceRequest
from smartbroker_plus_sdk._resources._validation import validate_path_segment


def build_get_crypto_prices_request(isin: str) -> ResourceRequest:
    """Describe ``GET /b2b/api/v1/marketstate?isin=<isin>``.

    Args:
        isin: ISIN identifier for the instrument.

    Returns:
        The frozen request descriptor.

    Raises:
        ValueError: If ``isin`` contains disallowed characters or is empty.
    """
    validate_path_segment(isin, "isin")
    return ResourceRequest(
        method="GET",
        path=f"{_B2B_BASE_PATH}/marketstate",
        query_params={"isin": isin},
    )
