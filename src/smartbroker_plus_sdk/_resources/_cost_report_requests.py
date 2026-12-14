"""Sync-pure request helpers for the Cost Reports resource.

All functions are pure over inputs apart from a debug log: no I/O, no httpx, no await.

See ``_portfolios_requests.py`` for the full pattern-setter conventions
(issue old#77 / PRD old#65).
"""

import logging

from smartbroker_plus_sdk._models._cost_report import CostReport
from smartbroker_plus_sdk._resources._b2b_base import _B2B_BASE_PATH
from smartbroker_plus_sdk._resources._request import ResourceRequest
from smartbroker_plus_sdk._resources._validation import validate_path_segment

logger = logging.getLogger(__name__)

_PORTFOLIO_ID_LABEL = "portfolio_id"
_EXANTE_REQUEST_ID_LABEL = "exante_request_id"


def cost_report_path(portfolio_id: str, exante_request_id: str) -> str:
    """Build the URL path for the cost report endpoint."""
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    validate_path_segment(exante_request_id, _EXANTE_REQUEST_ID_LABEL)
    return f"{_B2B_BASE_PATH}/portfolios/{portfolio_id}/orders/costreport/{exante_request_id}"


def build_get_cost_estimation_request(
    portfolio_id: str, exante_request_id: str
) -> ResourceRequest:
    """Describe ``GET /b2b/api/v1/portfolios/{portfolio_id}/orders/costreport/{exante_request_id}``."""
    return ResourceRequest(
        method="GET",
        path=cost_report_path(portfolio_id, exante_request_id),
    )


def prepare_get_cost_estimation(
    portfolio_id: str, exante_request_id: str
) -> tuple[ResourceRequest, type[CostReport]]:
    """Prepare the ``cost_report.get_cost_estimation`` request.

    Pure over inputs apart from a debug log. Returns the request and the
    ``CostReport`` response-model class the resource method passes to
    ``request``.

    Raises:
        ValueError: When ``portfolio_id`` or ``exante_request_id`` contains
            unsafe characters.
    """
    logger.debug(
        "Fetching cost report for portfolio %s, exante_request_id %s",
        portfolio_id,
        exante_request_id,
    )
    return (
        build_get_cost_estimation_request(portfolio_id, exante_request_id),
        CostReport,
    )
