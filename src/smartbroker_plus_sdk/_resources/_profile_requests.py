"""Sync-pure request helpers for the Profile resource.

All functions are pure over inputs apart from a debug log: no I/O, no httpx, no await.

See ``_portfolios_requests.py`` for the full pattern-setter conventions
(issue old#77 / PRD old#65).
"""

import logging

from smartbroker_plus_sdk._models._profile import CustomerProfileAccountNumbers
from smartbroker_plus_sdk._resources._b2b_base import _B2B_BASE_PATH
from smartbroker_plus_sdk._resources._request import ResourceRequest

logger = logging.getLogger(__name__)


def build_get_account_numbers_request() -> ResourceRequest:
    """Describe ``GET /b2b/api/v1/profiles/me/account-numbers``."""
    return ResourceRequest(
        method="GET", path=f"{_B2B_BASE_PATH}/profiles/me/account-numbers"
    )


def prepare_get_account_numbers() -> (
    tuple[ResourceRequest, type[CustomerProfileAccountNumbers]]
):
    """Prepare the ``profile.get_account_numbers`` request.

    Pure over inputs apart from a debug log. Returns the request and the
    ``CustomerProfileAccountNumbers`` response-model class the resource
    method passes to ``request``.
    """
    logger.debug("Fetching profile account numbers")
    return build_get_account_numbers_request(), CustomerProfileAccountNumbers
