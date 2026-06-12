"""Sync-pure request helpers for the Exchange Mapping resource.

All functions are pure over inputs apart from a debug log: no I/O, no httpx, no await.
"""

import logging

from smartbroker_plus_sdk._models._exchange_mapping import ExchangeMappingList
from smartbroker_plus_sdk._resources._request import ResourceRequest

_PATH = "/trading/api/v1/exchangeMappingList"

logger = logging.getLogger(__name__)


def build_list_request() -> ResourceRequest:
    """Describe ``GET /trading/api/v1/exchangeMappingList``."""
    return ResourceRequest(method="GET", path=_PATH)


def prepare_list() -> tuple[ResourceRequest, type[ExchangeMappingList]]:
    """Prepare the ``exchange_mapping.list`` request.

    Pure over inputs apart from a debug log. Returns the request and the
    ``ExchangeMappingList`` response-model class the resource method
    passes to ``request``.
    """
    logger.debug("Listing exchange mappings")
    return build_list_request(), ExchangeMappingList
