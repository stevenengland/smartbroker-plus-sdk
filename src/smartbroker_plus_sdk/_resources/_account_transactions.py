# GENERATED FROM _account_transactions_async.py — DO NOT EDIT.
# Run `python tools/unasync.py` to regenerate after editing the source.
"""Account Transactions resource — list account transaction history."""

from typing import Optional

from smartbroker_plus_sdk._models._account_transactions import (
    AccountTransactions as AccountTransactionsModel,
)
from smartbroker_plus_sdk._models._account_transactions_v2 import (
    AccountTransactionsV2 as AccountTransactionsV2Model,
)
from smartbroker_plus_sdk._resources._account_transactions_requests import (
    AccountTransactionListFilters,
    AccountTransactionV2ListFilters,
    prepare_get_account_transactions,
    prepare_get_account_transactions_v2,
)
from smartbroker_plus_sdk._transport._http_transport import HttpTransport


class AccountTransactions:
    """Resource for the Account Transactions API endpoints."""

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
        req, model = prepare_get_account_transactions(portfolio_id, account_id, filters)
        return self._http.request(
            req.method,
            req.path,
            response_model=model,
            query_params=req.query_params,
        )

    def get_account_transactions_v2(
        self,
        portfolio_id: str,
        account_number: str,
        *,
        filters: Optional[AccountTransactionV2ListFilters] = None,
    ) -> AccountTransactionsV2Model:
        """List all transactions for an account through the V2 endpoint.

        The V2 record nests the account, counterparty and security blocks the
        flat V1 row leaves out. The V1 method is unaffected and keeps its own
        signature and return type.

        Args:
            portfolio_id: The portfolio identifier.
            account_number: The cash settlement account number
                (``Portfolio.accounts[].account_id``). The securities account
                number is rejected by the vendor.
            filters: Optional pagination and sorting parameters.

        Returns:
            V2 account transactions response.
        """
        req, model = prepare_get_account_transactions_v2(
            portfolio_id, account_number, filters
        )
        return self._http.request(
            req.method,
            req.path,
            response_model=model,
            query_params=req.query_params,
        )
