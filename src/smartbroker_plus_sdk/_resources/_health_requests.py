"""Sync-pure request helpers for the Health resource.

All functions are pure: no I/O, no httpx, no side effects.

See ``_portfolios_requests.py`` for the full pattern-setter conventions
(issue #77 / PRD #65).
"""

from smartbroker_plus_sdk._resources._request import ResourceRequest


def build_check_health_request() -> ResourceRequest:
    """Describe ``GET /v1/health`` — API availability probe."""
    return ResourceRequest(method="GET", path="/v1/health")
