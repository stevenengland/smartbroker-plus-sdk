"""Sync-pure request helpers for the Account Transactions resource.

All functions are pure over inputs apart from a debug log: no I/O, no httpx, no await.

See ``_portfolios_requests.py`` for the full pattern-setter conventions
(issue #77 / PRD #65).
"""

import logging
from dataclasses import dataclass, field
from typing import Optional

from smartbroker_plus_sdk._models._account_transactions import (
    AccountTransactions as AccountTransactionsModel,
)
from smartbroker_plus_sdk._models._common import SortDirection
from smartbroker_plus_sdk._models._paging import Paging
from smartbroker_plus_sdk._resources._b2b_base import _B2B_BASE_PATH
from smartbroker_plus_sdk._resources._request import ResourceRequest
from smartbroker_plus_sdk._resources._validation import validate_path_segment

logger = logging.getLogger(__name__)

_PORTFOLIO_ID_LABEL = "portfolio_id"
_ACCOUNT_ID_LABEL = "account_id"


@dataclass(frozen=True)
class AccountTransactionListFilters:
    """Query parameters for account transaction list endpoints."""

    paging: Paging = field(default_factory=Paging)
    sort_direction: Optional[SortDirection] = None
    sort_columns: Optional[list[str]] = None


def account_transactions_path(portfolio_id: str, account_id: str) -> str:
    """Build the URL path for the account transactions endpoint."""
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    validate_path_segment(account_id, _ACCOUNT_ID_LABEL)
    return (
        f"{_B2B_BASE_PATH}/portfolios/{portfolio_id}/accounttransactions/{account_id}"
    )


def build_get_account_transactions_request(
    portfolio_id: str,
    account_id: str,
    filters: Optional[AccountTransactionListFilters] = None,
) -> ResourceRequest:
    """Describe ``GET /b2b/api/v1/portfolios/{id}/accounttransactions/{id}``."""
    return ResourceRequest(
        method="GET",
        path=account_transactions_path(portfolio_id, account_id),
        query_params=_build_query_params(filters),
    )


def prepare_get_account_transactions(
    portfolio_id: str,
    account_id: str,
    filters: Optional[AccountTransactionListFilters] = None,
) -> tuple[ResourceRequest, type[AccountTransactionsModel]]:
    """Prepare the ``account_transactions.get_account_transactions`` request.

    Pure over inputs apart from a debug log. Returns the request and the
    ``AccountTransactions`` response-model class the resource method passes to
    ``request``.

    Raises:
        ValueError: When ``portfolio_id`` or ``account_id`` contains unsafe
            characters.
    """
    logger.debug(
        "Listing account transactions for portfolio %s, account %s",
        portfolio_id,
        account_id,
    )
    return (
        build_get_account_transactions_request(portfolio_id, account_id, filters),
        AccountTransactionsModel,
    )


def _build_query_params(
    filters: Optional[AccountTransactionListFilters],
) -> Optional[dict[str, str | list[str]]]:
    if filters is None:
        return None
    query: dict[str, str | list[str]] = {}
    query.update(filters.paging.to_query_params())
    if filters.sort_direction is not None:
        query["sortDirection"] = filters.sort_direction.value
    if filters.sort_columns is not None:
        query["sortColumns"] = filters.sort_columns
    return query
