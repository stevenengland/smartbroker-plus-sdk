"""Transactions resource — list pending TAN transactions and poll status."""

from smartbroker_plus_sdk._models._transactions import Transaction, TransactionStatus
from smartbroker_plus_sdk._resources._transactions_requests import (
    prepare_get_status,
    prepare_list_pending,
)
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)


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
        req, model = prepare_list_pending()
        return self._http.request_list(req.method, req.path, response_model=model)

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
        req, model = prepare_get_status(transaction_id)
        return self._http.request(req.method, req.path, response_model=model)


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
        req, model = prepare_list_pending()
        return await self._http.request_list(req.method, req.path, response_model=model)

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
        req, model = prepare_get_status(transaction_id)
        return await self._http.request(req.method, req.path, response_model=model)
