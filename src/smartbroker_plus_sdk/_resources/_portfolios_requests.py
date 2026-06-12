"""Sync-pure request helpers for the Portfolios resource.

All functions are pure over inputs apart from a debug log: no I/O, no httpx, no await.

Conventions — pattern-setter (issue #77 / PRD #65). Every subsequent
resource slice follows this shape:

- Helper module ``_<resource>_requests.py`` owns path, body, and query
  construction. Sync-pure: no httpx, no I/O, no await; debug log only.
- One ``build_<operation>_request(...) -> ResourceRequest`` per public
  method on ``<Resource>`` / ``Async<Resource>``.
- ``ResourceRequest`` lives in ``_resources/_request.py``: frozen, with
  ``method``, ``path``, ``json_body``, ``query_params``, ``headers``.
  Response model (single vs list) stays with the dispatch line.
- Tests: pure-helper tests live in
  ``tests/resources/test_<resource>_requests.py`` (no httpx, no mockito).
  Dispatch tests in ``tests/resources/test_<resource>.py`` stay minimal
  (one sync + one async per method) and mock the transport directly.
"""

import logging

from smartbroker_plus_sdk._models._portfolios import Portfolio
from smartbroker_plus_sdk._resources._b2b_base import _B2B_BASE_PATH
from smartbroker_plus_sdk._resources._request import ResourceRequest

logger = logging.getLogger(__name__)


def build_get_portfolios_request() -> ResourceRequest:
    """Describe ``GET /b2b/api/v1/portfolios`` — list all customer portfolios."""
    return ResourceRequest(method="GET", path=f"{_B2B_BASE_PATH}/portfolios")


def prepare_get_portfolios() -> tuple[ResourceRequest, type[Portfolio]]:
    """Prepare the ``portfolios.get_portfolios`` request.

    Pure over inputs apart from a debug log. Returns the request and the
    ``Portfolio`` response-model class the resource method passes to
    ``request_list``.
    """
    logger.debug("Listing portfolios")
    return build_get_portfolios_request(), Portfolio
