"""Sync-pure request helpers for the Positions resource.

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


@dataclass(frozen=True)
class PositionListFilters:
    """Query parameters for position list endpoints."""

    page_offset: Optional[int] = None
    page_size: Optional[int] = None
    sort_direction: Optional[SortDirection] = None
    sort_columns: Optional[list[str]] = None

    def __post_init__(self) -> None:
        validate_pagination(self.page_offset, self.page_size)


def positions_path(
    portfolio_id: str,
    account_number: Optional[str] = None,
) -> str:
    """Build the URL path for the positions endpoint."""
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    if account_number is not None:
        validate_path_segment(account_number, "account_number")
        return f"{_B2B_BASE_PATH}/portfolios/{portfolio_id}/account/{account_number}/positions"
    return f"{_B2B_BASE_PATH}/portfolios/{portfolio_id}/positions"


def build_list_positions_request(
    portfolio_id: str,
    filters: Optional[PositionListFilters] = None,
) -> ResourceRequest:
    """Describe ``GET /b2b/api/v1/portfolios/{id}/positions``."""
    return ResourceRequest(
        method="GET",
        path=positions_path(portfolio_id),
        query_params=_build_query_params(filters),
    )


def build_list_positions_for_account_request(
    portfolio_id: str,
    account_number: str,
    filters: Optional[PositionListFilters] = None,
) -> ResourceRequest:
    """Describe ``GET /b2b/api/v1/portfolios/{id}/account/{id}/positions``."""
    return ResourceRequest(
        method="GET",
        path=positions_path(portfolio_id, account_number),
        query_params=_build_query_params(filters),
    )


def _build_query_params(
    filters: Optional[PositionListFilters],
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
