"""Sync-pure request helpers for the Transactions resource.

All functions are pure over inputs apart from a debug log: no I/O, no httpx, no await.

See ``_portfolios_requests.py`` for the full pattern-setter conventions
(issue #77 / PRD #65).
"""

import logging

from smartbroker_plus_sdk._models._transactions import Transaction, TransactionStatus
from smartbroker_plus_sdk._resources._request import ResourceRequest
from smartbroker_plus_sdk._resources._validation import validate_path_segment

logger = logging.getLogger(__name__)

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


def prepare_list_pending() -> tuple[ResourceRequest, type[Transaction]]:
    """Prepare the ``transactions.list_pending`` request.

    Pure over inputs apart from a debug log. Returns the request and the
    ``Transaction`` response-model class the resource method passes to
    ``request_list``.
    """
    logger.debug("Listing pending transactions")
    return build_list_pending_request(), Transaction


def prepare_get_status(
    transaction_id: str,
) -> tuple[ResourceRequest, type[TransactionStatus]]:
    """Prepare the ``transactions.get_status`` request.

    Pure over inputs apart from a debug log. Returns the request and the
    ``TransactionStatus`` response-model class the resource method passes to
    ``request``.

    Raises:
        ValueError: When ``transaction_id`` contains unsafe characters.
    """
    logger.debug("Getting status for transaction %s", transaction_id)
    return build_get_status_request(transaction_id), TransactionStatus
