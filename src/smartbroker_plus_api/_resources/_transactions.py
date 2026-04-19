"""Transactions resource — list pending TAN transactions and poll status."""

import logging

from smartbroker_plus_api._models._transactions import Transaction, TransactionStatus
from smartbroker_plus_api._resources._validation import validate_path_segment
from smartbroker_plus_api._transport._urls import absolute_url
from smartbroker_plus_api._transport._bearer_http_client import (
    AsyncBearerHttpClient,
    BearerHttpClient,
)

logger = logging.getLogger(__name__)

_GET = "GET"
_TRANSACTION_ID_LABEL = "transaction_id"
_BASE_PATH = "/transaction-service/api/v1"


def _pending_url(base_url: str) -> str:
    return absolute_url(base_url, f"{_BASE_PATH}/transactions/me")


def _status_url(base_url: str, transaction_id: str) -> str:
    validate_path_segment(transaction_id, _TRANSACTION_ID_LABEL)
    return absolute_url(
        base_url,
        f"{_BASE_PATH}/transactions/me/{transaction_id}/status",
    )


class TransactionsResource:
    """Sync resource for the transaction-service API."""

    def __init__(self, http: BearerHttpClient, base_url: str) -> None:
        self._http = http
        self._base_url = base_url

    def list_pending(self) -> list[Transaction]:
        """Retrieve all pending TAN transactions.

        Returns:
            List of pending Transaction objects (may be empty).

        Raises:
            SmartbrokerApiError: On HTTP error responses.
        """
        logger.debug("Listing pending transactions")
        return self._http.request_list(
            _GET,
            _pending_url(self._base_url),
            response_model=Transaction,
        )

    def get_status(self, transaction_id: str) -> TransactionStatus:
        """Retrieve the status of a specific transaction.

        Args:
            transaction_id: UUID of the transaction to look up.

        Returns:
            The TransactionStatus for the given transaction.

        Raises:
            ValidationError: If transaction_id contains unsafe characters.
            SmartbrokerApiError: On HTTP error responses.
        """
        logger.debug("Getting status for transaction %s", transaction_id)
        return self._http.request(
            _GET,
            _status_url(self._base_url, transaction_id),
            response_model=TransactionStatus,
        )


class AsyncTransactionsResource:
    """Async resource for the transaction-service API."""

    def __init__(self, http: AsyncBearerHttpClient, base_url: str) -> None:
        self._http = http
        self._base_url = base_url

    async def list_pending(self) -> list[Transaction]:
        """Retrieve all pending TAN transactions.

        Returns:
            List of pending Transaction objects (may be empty).

        Raises:
            SmartbrokerApiError: On HTTP error responses.
        """
        logger.debug("Listing pending transactions")
        return await self._http.request_list(
            _GET,
            _pending_url(self._base_url),
            response_model=Transaction,
        )

    async def get_status(self, transaction_id: str) -> TransactionStatus:
        """Retrieve the status of a specific transaction.

        Args:
            transaction_id: UUID of the transaction to look up.

        Returns:
            The TransactionStatus for the given transaction.

        Raises:
            ValidationError: If transaction_id contains unsafe characters.
            SmartbrokerApiError: On HTTP error responses.
        """
        logger.debug("Getting status for transaction %s", transaction_id)
        return await self._http.request(
            _GET,
            _status_url(self._base_url, transaction_id),
            response_model=TransactionStatus,
        )
