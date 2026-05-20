"""Sync-pure request helpers for the Exchange Mapping resource.

All functions are pure: no I/O, no httpx, no side effects.
"""

from smartbroker_plus_sdk._resources._request import ResourceRequest

_PATH = "/trading/api/v1/exchangeMappingList"


def build_list_request() -> ResourceRequest:
    """Describe ``GET /trading/api/v1/exchangeMappingList``."""
    return ResourceRequest(method="GET", path=_PATH)
