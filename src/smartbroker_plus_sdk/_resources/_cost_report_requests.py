"""Sync-pure request helpers for the Cost Reports resource.

All functions are pure: no I/O, no httpx, no side effects.

See ``_portfolios_requests.py`` for the full pattern-setter conventions
(issue #77 / PRD #65).
"""

from smartbroker_plus_sdk._resources._b2b_base import _B2B_BASE_PATH
from smartbroker_plus_sdk._resources._request import ResourceRequest
from smartbroker_plus_sdk._resources._validation import validate_path_segment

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
