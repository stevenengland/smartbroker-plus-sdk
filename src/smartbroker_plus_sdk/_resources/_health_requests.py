"""Request helpers for the Health resource.

``build_check_health_request`` is pure (no I/O, no httpx, no side effects).
``prepare_check`` emits a debug log but is otherwise pure over inputs.

See ``_portfolios_requests.py`` for the full pattern-setter conventions
(issue old#77 / PRD old#65).
"""

import logging

from smartbroker_plus_sdk._resources._b2b_base import _B2B_BASE_PATH
from smartbroker_plus_sdk._resources._request import ResourceRequest

logger = logging.getLogger(__name__)


def build_check_health_request() -> ResourceRequest:
    """Describe ``GET /b2b/api/v1/health`` — API availability probe."""
    return ResourceRequest(method="GET", path=f"{_B2B_BASE_PATH}/health")


def prepare_check() -> tuple[ResourceRequest, None]:
    """Prepare the ``health.check`` request.

    Pure over inputs apart from a debug log. The model slot is ``None``
    because the endpoint defines no response body — the resource method
    calls ``request_void`` and ignores it.
    """
    logger.debug("Checking API health")
    return build_check_health_request(), None
