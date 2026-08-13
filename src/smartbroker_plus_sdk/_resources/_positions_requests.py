"""Sync-pure request helpers for the Positions resource.

All functions are pure over inputs apart from a debug log: no I/O, no httpx, no await.

See ``_portfolios_requests.py`` for the full pattern-setter conventions
(issue #77 / PRD #65).
"""

import logging
from dataclasses import dataclass, field, replace
from typing import Optional

from smartbroker_plus_sdk._models._common import SortDirection
from smartbroker_plus_sdk._models._paging import Paging
from smartbroker_plus_sdk._models._positions import Positions as PositionsModel
from smartbroker_plus_sdk._resources._b2b_base import _B2B_BASE_PATH
from smartbroker_plus_sdk._resources._request import ResourceRequest
from smartbroker_plus_sdk._resources._validation import validate_path_segment

logger = logging.getLogger(__name__)

_PORTFOLIO_ID_LABEL = "portfolio_id"


@dataclass(frozen=True)
class PositionListFilters:
    """Query parameters for position list endpoints."""

    paging: Paging = field(default_factory=Paging)
    sort_direction: Optional[SortDirection] = None
    sort_columns: Optional[list[str]] = None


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
    query: dict[str, str | list[str]] = dict(filters.paging.to_query_params())
    if filters.sort_direction is not None:
        query["sortDirection"] = filters.sort_direction.value
    if filters.sort_columns is not None:
        query["sortColumns"] = filters.sort_columns
    return query


def prepare_get_positions(
    portfolio_id: str,
    *,
    filters: Optional[PositionListFilters] = None,
) -> tuple[ResourceRequest, type[PositionsModel]]:
    """Build the list-positions request and its response model."""
    logger.debug("Listing positions for portfolio %s", portfolio_id)
    request = build_list_positions_request(portfolio_id, filters)
    return request, PositionsModel


def prepare_get_positions_for_account(
    portfolio_id: str,
    account_number: str,
    *,
    filters: Optional[PositionListFilters] = None,
) -> tuple[ResourceRequest, type[PositionsModel]]:
    """Build the account-scoped list-positions request and its response model."""
    logger.debug(
        "Listing positions for portfolio %s, account %s",
        portfolio_id,
        account_number,
    )
    request = build_list_positions_for_account_request(
        portfolio_id, account_number, filters
    )
    return request, PositionsModel


def check_iter_all_paging(filters: PositionListFilters) -> None:
    """Reject caller-preset paging — ``iter_all`` manages pagination itself.

    Raises:
        ValueError: When ``filters.paging`` differs from the default ``Paging()``.
    """
    if filters.paging != Paging():
        raise ValueError(
            "iter_all manages pagination; filters must not preset paging "
            "(page_offset/page_size are managed automatically)",
        )


def iter_all_page_filters(
    filters: PositionListFilters,
    *,
    page_ordinal: int,
    page_size: int,
) -> PositionListFilters:
    """Compute the per-page filters for the ``page_ordinal``-th ``iter_all`` page.

    Drives the ``for``/``async for`` loop in the resource bodies: callers
    invoke this once per page with an incrementing ``page_ordinal``. Ordinals
    count pages from 1; the vendor's ``pageOffset`` counts rows, so the emitted
    sequence advances by ``page_size``. :meth:`Paging.for_page` owns that
    conversion.
    """
    return replace(filters, paging=Paging.for_page(page_ordinal, page_size))
