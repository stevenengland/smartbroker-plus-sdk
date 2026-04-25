"""Sync-pure request helpers for the Transactions resource.

All functions are pure: no I/O, no httpx, no side effects.

See ``_portfolios_requests.py`` for the full pattern-setter conventions
(issue #77 / PRD #65).
"""

from smartbroker_plus_sdk._resources._request import ResourceRequest
from smartbroker_plus_sdk._resources._validation import validate_path_segment

_TRANSACTION_ID_LABEL = "transaction_id"
_BASE_PATH = "/transaction-service/api/v1"


def pending_transactions_path() -> str:
    """Build the URL path for the pending transactions endpoint."""
    return f"{_BASE_PATH}/transactions/me"


def transaction_status_path(transaction_id: str) -> str:
    """Build the URL path for a specific transaction's status."""
    validate_path_segment(transaction_id, _TRANSACTION_ID_LABEL)
    return f"{_BASE_PATH}/transactions/me/{transaction_id}/status"


def build_list_pending_request() -> ResourceRequest:
    """Describe ``GET /transaction-service/api/v1/transactions/me``."""
    return ResourceRequest(method="GET", path=pending_transactions_path())


def build_get_status_request(transaction_id: str) -> ResourceRequest:
    """Describe ``GET /transaction-service/api/v1/transactions/me/{id}/status``."""
    return ResourceRequest(method="GET", path=transaction_status_path(transaction_id))
