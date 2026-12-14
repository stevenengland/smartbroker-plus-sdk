"""Sync-pure request helpers for the Marketstate resource.

All functions are pure over inputs apart from a debug log: no I/O, no httpx, no await. Path-segment
validation runs here so invalid input fails fast without touching the
transport.

See ``_portfolios_requests.py`` for the full pattern-setter conventions
(issue old#77 / PRD old#65).
"""

import logging

from smartbroker_plus_sdk._models._marketstate import Marketstate as MarketstateModel
from smartbroker_plus_sdk._resources._b2b_base import _B2B_BASE_PATH
from smartbroker_plus_sdk._resources._request import ResourceRequest
from smartbroker_plus_sdk._resources._validation import validate_path_segment

logger = logging.getLogger(__name__)


def build_get_crypto_prices_request(isin: str) -> ResourceRequest:
    """Describe ``GET /b2b/api/v1/marketstate?isin=<isin>``.

    The endpoint serves the Baader crypto feed only, and swagger's
    instrument-neutral ``isin`` does not say so. A securities ISIN
    answers with an unhandled server error. No client-side filtering is
    applied here: the restriction is the server's, and a future widening
    should become visible without an SDK change.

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


def prepare_get_crypto_prices(
    isin: str,
) -> tuple[ResourceRequest, type[MarketstateModel]]:
    """Prepare the ``marketstate.get_crypto_prices`` request.

    Pure over inputs apart from a debug log. Returns the request and the
    ``Marketstate`` response-model class the resource method passes to
    ``request``.

    Raises:
        ValueError: If ``isin`` contains disallowed characters or is empty.
    """
    logger.debug("Getting crypto prices for ISIN %s", isin)
    return build_get_crypto_prices_request(isin), MarketstateModel
