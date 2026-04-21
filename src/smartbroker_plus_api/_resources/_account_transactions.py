"""Account Transactions resource — list account transaction history."""

import logging
from dataclasses import dataclass
from typing import Optional

from smartbroker_plus_api._models._account_transactions import (
    AccountTransactions as AccountTransactionsModel,
)
from smartbroker_plus_api._models._common import SortDirection
from smartbroker_plus_api._resources._validation import (
    validate_pagination,
    validate_path_segment,
)
from smartbroker_plus_api._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)

logger = logging.getLogger(__name__)

_GET = "GET"
_PORTFOLIO_ID_LABEL = "portfolio_id"
_ACCOUNT_NUMBER_LABEL = "account_number"


def _account_transactions_path(portfolio_id: str, account_number: str) -> str:
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    validate_path_segment(account_number, _ACCOUNT_NUMBER_LABEL)
    return f"/v1/portfolios/{portfolio_id}/accounttransactions/{account_number}"


def _build_account_transactions_params(
    filters: Optional["AccountTransactionListFilters"],
) -> Optional[dict[str, str | list[str]]]:
    if filters is None:
        return None
    query: dict[str, str | list[str]] = {}
    if filters.page_offset is not None:
        query["pageOffset"] = str(filters.page_offset)
    if filters.page_size is not None:
        query["pageSize"] = str(filters.page_size)
    if filters.sort_direction is not None:
        query["sortDirection"] = filters.sort_direction.value
    if filters.sort_columns is not None:
        query["sortColumns"] = filters.sort_columns
    return query or None


@dataclass(frozen=True)
class AccountTransactionListFilters:
    """Query parameters for account transaction list endpoints."""

    page_offset: Optional[int] = None
    page_size: Optional[int] = None
    sort_direction: Optional[SortDirection] = None
    sort_columns: Optional[list[str]] = None

    def __post_init__(self) -> None:
        validate_pagination(self.page_offset, self.page_size)


class AccountTransactions:
    """Sync resource for the Account Transactions API endpoints."""

    def __init__(self, http: HttpTransport) -> None:
        self._http = http

    def get_account_transactions(
        self,
        portfolio_id: str,
        account_number: str,
        *,
        filters: Optional[AccountTransactionListFilters] = None,
    ) -> AccountTransactionsModel:
        """List all transactions for an account.

        Args:
            portfolio_id: The portfolio identifier.
            account_number: The account number.
            filters: Optional pagination and sorting parameters.

        Returns:
            Account transactions response.
        """
        logger.debug(
            "Listing account transactions for portfolio %s, account %s",
            portfolio_id,
            account_number,
        )
        return self._http.request(
            _GET,
            _account_transactions_path(portfolio_id, account_number),
            response_model=AccountTransactionsModel,
            query_params=_build_account_transactions_params(filters),
        )


class AsyncAccountTransactions:
    """Async resource for the Account Transactions API endpoints."""

    def __init__(self, http: AsyncHttpTransport) -> None:
        self._http = http

    async def get_account_transactions(
        self,
        portfolio_id: str,
        account_number: str,
        *,
        filters: Optional[AccountTransactionListFilters] = None,
    ) -> AccountTransactionsModel:
        """List all transactions for an account.

        Args:
            portfolio_id: The portfolio identifier.
            account_number: The account number.
            filters: Optional pagination and sorting parameters.

        Returns:
            Account transactions response.
        """
        logger.debug(
            "Listing account transactions for portfolio %s, account %s",
            portfolio_id,
            account_number,
        )
        return await self._http.request(
            _GET,
            _account_transactions_path(portfolio_id, account_number),
            response_model=AccountTransactionsModel,
            query_params=_build_account_transactions_params(filters),
        )
