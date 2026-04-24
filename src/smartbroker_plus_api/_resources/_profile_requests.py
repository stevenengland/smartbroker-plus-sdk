"""Sync-pure request helpers for the Profile resource.

All functions are pure: no I/O, no httpx, no side effects.

See ``_portfolios_requests.py`` for the full pattern-setter conventions
(issue #77 / PRD #65).
"""

from smartbroker_plus_api._resources._request import ResourceRequest


def build_get_account_numbers_request() -> ResourceRequest:
    """Describe ``GET /v1/profiles/me/account-numbers``."""
    return ResourceRequest(method="GET", path="/v1/profiles/me/account-numbers")
