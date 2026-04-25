"""Transactions resource — list pending TAN transactions and poll status."""

import logging

from smartbroker_plus_sdk._models._transactions import Transaction, TransactionStatus
from smartbroker_plus_sdk._resources._transactions_requests import (
    build_get_status_request,
    build_list_pending_request,
)
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)

logger = logging.getLogger(__name__)


class TransactionsResource:
    """Sync resource for the transaction-service API."""

    def __init__(self, http: HttpTransport) -> None:
        self._http = http

    def list_pending(self) -> list[Transaction]:
        """Retrieve all pending TAN transactions.

        Returns:
            List of pending Transaction objects (may be empty).

        Raises:
            SmartbrokerApiError: On HTTP error responses.
        """
        logger.debug("Listing pending transactions")
        req = build_list_pending_request()
        return self._http.request_list(req.method, req.path, response_model=Transaction)

    def get_status(self, transaction_id: str) -> TransactionStatus:
        """Retrieve the status of a specific transaction.

        Args:
            transaction_id: UUID of the transaction to look up.

        Returns:
            The TransactionStatus for the given transaction.

        Raises:
            ValueError: If transaction_id contains unsafe characters.
            SmartbrokerApiError: On HTTP error responses.
        """
        logger.debug("Getting status for transaction %s", transaction_id)
        req = build_get_status_request(transaction_id)
        return self._http.request(
            req.method, req.path, response_model=TransactionStatus
        )


class AsyncTransactionsResource:
    """Async resource for the transaction-service API."""

    def __init__(self, http: AsyncHttpTransport) -> None:
        self._http = http

    async def list_pending(self) -> list[Transaction]:
        """Retrieve all pending TAN transactions.

        Returns:
            List of pending Transaction objects (may be empty).

        Raises:
            SmartbrokerApiError: On HTTP error responses.
        """
        logger.debug("Listing pending transactions")
        req = build_list_pending_request()
        return await self._http.request_list(
            req.method, req.path, response_model=Transaction
        )

    async def get_status(self, transaction_id: str) -> TransactionStatus:
        """Retrieve the status of a specific transaction.

        Args:
            transaction_id: UUID of the transaction to look up.

        Returns:
            The TransactionStatus for the given transaction.

        Raises:
            ValueError: If transaction_id contains unsafe characters.
            SmartbrokerApiError: On HTTP error responses.
        """
        logger.debug("Getting status for transaction %s", transaction_id)
        req = build_get_status_request(transaction_id)
        return await self._http.request(
            req.method, req.path, response_model=TransactionStatus
        )
