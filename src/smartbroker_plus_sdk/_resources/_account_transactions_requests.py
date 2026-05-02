"""Sync-pure request helpers for the Account Transactions resource.

All functions are pure: no I/O, no httpx, no side effects.

See ``_portfolios_requests.py`` for the full pattern-setter conventions
(issue #77 / PRD #65).
"""

from dataclasses import dataclass
from typing import Optional

from smartbroker_plus_sdk._models._common import SortDirection
from smartbroker_plus_sdk._resources._b2b_base import _B2B_BASE_PATH
from smartbroker_plus_sdk._resources._request import ResourceRequest
from smartbroker_plus_sdk._resources._validation import (
    validate_pagination,
    validate_path_segment,
)

_PORTFOLIO_ID_LABEL = "portfolio_id"
_ACCOUNT_NUMBER_LABEL = "account_number"


@dataclass(frozen=True)
class AccountTransactionListFilters:
    """Query parameters for account transaction list endpoints."""

    page_offset: Optional[int] = None
    page_size: Optional[int] = None
    sort_direction: Optional[SortDirection] = None
    sort_columns: Optional[list[str]] = None

    def __post_init__(self) -> None:
        validate_pagination(self.page_offset, self.page_size)


def account_transactions_path(portfolio_id: str, account_number: str) -> str:
    """Build the URL path for the account transactions endpoint."""
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    validate_path_segment(account_number, _ACCOUNT_NUMBER_LABEL)
    return f"{_B2B_BASE_PATH}/portfolios/{portfolio_id}/accounttransactions/{account_number}"


def build_get_account_transactions_request(
    portfolio_id: str,
    account_number: str,
    filters: Optional[AccountTransactionListFilters] = None,
) -> ResourceRequest:
    """Describe ``GET /b2b/api/v1/portfolios/{id}/accounttransactions/{id}``."""
    return ResourceRequest(
        method="GET",
        path=account_transactions_path(portfolio_id, account_number),
        query_params=_build_query_params(filters),
    )


def _build_query_params(
    filters: Optional[AccountTransactionListFilters],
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
