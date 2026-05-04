"""Account Transactions resource — list account transaction history."""

import logging
from typing import Optional

from smartbroker_plus_sdk._models._account_transactions import (
    AccountTransactions as AccountTransactionsModel,
)
from smartbroker_plus_sdk._resources._account_transactions_requests import (
    AccountTransactionListFilters,
    build_get_account_transactions_request,
)
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)

logger = logging.getLogger(__name__)


class AccountTransactions:
    """Sync resource for the Account Transactions API endpoints."""

    def __init__(self, http: HttpTransport) -> None:
        self._http = http

    def get_account_transactions(
        self,
        portfolio_id: str,
        account_id: str,
        *,
        filters: Optional[AccountTransactionListFilters] = None,
    ) -> AccountTransactionsModel:
        """List all transactions for an account.

        Args:
            portfolio_id: The portfolio identifier.
            account_id: The cash settlement account ID (``Portfolio.accounts[].accountId``).
            filters: Optional pagination and sorting parameters.

        Returns:
            Account transactions response.
        """
        logger.debug(
            "Listing account transactions for portfolio %s, account %s",
            portfolio_id,
            account_id,
        )
        req = build_get_account_transactions_request(portfolio_id, account_id, filters)
        return self._http.request(
            req.method,
            req.path,
            response_model=AccountTransactionsModel,
            query_params=req.query_params,
        )


class AsyncAccountTransactions:
    """Async resource for the Account Transactions API endpoints."""

    def __init__(self, http: AsyncHttpTransport) -> None:
        self._http = http

    async def get_account_transactions(
        self,
        portfolio_id: str,
        account_id: str,
        *,
        filters: Optional[AccountTransactionListFilters] = None,
    ) -> AccountTransactionsModel:
        """List all transactions for an account.

        Args:
            portfolio_id: The portfolio identifier.
            account_id: The cash settlement account ID (``Portfolio.accounts[].accountId``).
            filters: Optional pagination and sorting parameters.

        Returns:
            Account transactions response.
        """
        logger.debug(
            "Listing account transactions for portfolio %s, account %s",
            portfolio_id,
            account_id,
        )
        req = build_get_account_transactions_request(portfolio_id, account_id, filters)
        return await self._http.request(
            req.method,
            req.path,
            response_model=AccountTransactionsModel,
            query_params=req.query_params,
        )
