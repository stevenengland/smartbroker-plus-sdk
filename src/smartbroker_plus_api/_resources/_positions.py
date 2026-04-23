"""Positions resource — list portfolio positions."""

import logging
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, replace
from typing import Optional

from smartbroker_plus_api._models._common import SortDirection
from smartbroker_plus_api._models._positions import (
    Position,
    Positions as PositionsModel,
)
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


def _positions_path(
    portfolio_id: str,
    account_id: Optional[str] = None,
) -> str:
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    if account_id is not None:
        validate_path_segment(account_id, "account_id")
        return f"/v1/portfolios/{portfolio_id}" f"/account/{account_id}/positions"
    return f"/v1/portfolios/{portfolio_id}/positions"


def _build_positions_params(
    filters: Optional["PositionListFilters"],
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
class PositionListFilters:
    """Query parameters for position list endpoints."""

    page_offset: Optional[int] = None
    page_size: Optional[int] = None
    sort_direction: Optional[SortDirection] = None
    sort_columns: Optional[list[str]] = None

    def __post_init__(self) -> None:
        validate_pagination(self.page_offset, self.page_size)


class Positions:
    """Sync resource for the Positions API endpoints."""

    def __init__(self, http: HttpTransport) -> None:
        self._http = http

    def get_positions(
        self,
        portfolio_id: str,
        *,
        filters: Optional[PositionListFilters] = None,
    ) -> PositionsModel:
        """List positions for the default account of a portfolio.

        Args:
            portfolio_id: The portfolio identifier.
            filters: Optional pagination and sorting parameters.

        Returns:
            Paginated positions response.
        """
        logger.debug("Listing positions for portfolio %s", portfolio_id)
        return self._http.request(
            _GET,
            _positions_path(portfolio_id),
            response_model=PositionsModel,
            query_params=_build_positions_params(filters),
        )

    def get_positions_for_account(
        self,
        portfolio_id: str,
        account_id: str,
        *,
        filters: Optional[PositionListFilters] = None,
    ) -> PositionsModel:
        """List positions for a specific account of a portfolio.

        Args:
            portfolio_id: The portfolio identifier.
            account_id: The account identifier (e.g. crypto account).
            filters: Optional pagination and sorting parameters.

        Returns:
            Paginated positions response.
        """
        logger.debug(
            "Listing positions for portfolio %s, account %s",
            portfolio_id,
            account_id,
        )
        return self._http.request(
            _GET,
            _positions_path(portfolio_id, account_id),
            response_model=PositionsModel,
            query_params=_build_positions_params(filters),
        )

    def iter_all(
        self,
        portfolio_id: str,
        *,
        filters: Optional[PositionListFilters] = None,
        account_id: Optional[str] = None,
        page_size: int = 100,
    ) -> Iterator[Position]:
        """Yield every Position across all pages.

        Args:
            portfolio_id: The portfolio identifier.
            filters: Base query filters; must not have page_offset/page_size set.
            account_id: Optional account identifier for account-scoped listing.
            page_size: Number of items to fetch per page.

        Raises:
            ValueError: When filters.page_offset or filters.page_size is set.
        """
        base = filters or PositionListFilters()
        if base.page_offset is not None or base.page_size is not None:
            raise ValueError(
                "iter_all manages pagination; filters.page_offset/page_size must be None",
            )
        offset = 0
        while True:
            page = self._fetch_page(
                portfolio_id,
                account_id,
                replace(base, page_offset=offset, page_size=page_size),
            )
            yield from page.items
            offset += len(page.items)
            if offset >= page.total or not page.items:
                return

    def find_by_id(
        self,
        portfolio_id: str,
        isin: str,
        *,
        account_id: Optional[str] = None,
    ) -> Optional[Position]:
        """Fetch every page until the matching position is found, or None.

        Args:
            portfolio_id: The portfolio identifier.
            isin: The position ISIN to search for.
            account_id: Optional account identifier for account-scoped listing.

        Returns:
            The matching Position, or None if not found.
        """
        for position in self.iter_all(portfolio_id, account_id=account_id):
            if position.isin == isin:
                return position
        return None

    def _fetch_page(
        self,
        portfolio_id: str,
        account_id: Optional[str],
        page_filters: PositionListFilters,
    ) -> PositionsModel:
        if account_id is None:
            return self.get_positions(portfolio_id, filters=page_filters)
        return self.get_positions_for_account(
            portfolio_id, account_id, filters=page_filters
        )


class AsyncPositions:
    """Async resource for the Positions API endpoints."""

    def __init__(self, http: AsyncHttpTransport) -> None:
        self._http = http

    async def get_positions(
        self,
        portfolio_id: str,
        *,
        filters: Optional[PositionListFilters] = None,
    ) -> PositionsModel:
        """List positions for the default account of a portfolio.

        Args:
            portfolio_id: The portfolio identifier.
            filters: Optional pagination and sorting parameters.

        Returns:
            Paginated positions response.
        """
        logger.debug("Listing positions for portfolio %s", portfolio_id)
        return await self._http.request(
            _GET,
            _positions_path(portfolio_id),
            response_model=PositionsModel,
            query_params=_build_positions_params(filters),
        )

    async def get_positions_for_account(
        self,
        portfolio_id: str,
        account_id: str,
        *,
        filters: Optional[PositionListFilters] = None,
    ) -> PositionsModel:
        """List positions for a specific account of a portfolio.

        Args:
            portfolio_id: The portfolio identifier.
            account_id: The account identifier (e.g. crypto account).
            filters: Optional pagination and sorting parameters.

        Returns:
            Paginated positions response.
        """
        logger.debug(
            "Listing positions for portfolio %s, account %s",
            portfolio_id,
            account_id,
        )
        return await self._http.request(
            _GET,
            _positions_path(portfolio_id, account_id),
            response_model=PositionsModel,
            query_params=_build_positions_params(filters),
        )

    async def iter_all(
        self,
        portfolio_id: str,
        *,
        filters: Optional[PositionListFilters] = None,
        account_id: Optional[str] = None,
        page_size: int = 100,
    ) -> AsyncIterator[Position]:
        """Yield every Position across all pages.

        Args:
            portfolio_id: The portfolio identifier.
            filters: Base query filters; must not have page_offset/page_size set.
            account_id: Optional account identifier for account-scoped listing.
            page_size: Number of items to fetch per page.

        Raises:
            ValueError: When filters.page_offset or filters.page_size is set.
        """
        base = filters or PositionListFilters()
        if base.page_offset is not None or base.page_size is not None:
            raise ValueError(
                "iter_all manages pagination; filters.page_offset/page_size must be None",
            )
        offset = 0
        while True:
            page = await self._fetch_page(
                portfolio_id,
                account_id,
                replace(base, page_offset=offset, page_size=page_size),
            )
            for position in page.items:
                yield position
            offset += len(page.items)
            if offset >= page.total or not page.items:
                return

    async def find_by_id(
        self,
        portfolio_id: str,
        isin: str,
        *,
        account_id: Optional[str] = None,
    ) -> Optional[Position]:
        """Fetch every page until the matching position is found, or None.

        Args:
            portfolio_id: The portfolio identifier.
            isin: The position ISIN to search for.
            account_id: Optional account identifier for account-scoped listing.

        Returns:
            The matching Position, or None if not found.
        """
        async for position in self.iter_all(portfolio_id, account_id=account_id):
            if position.isin == isin:
                return position
        return None

    async def _fetch_page(
        self,
        portfolio_id: str,
        account_id: Optional[str],
        page_filters: PositionListFilters,
    ) -> PositionsModel:
        if account_id is None:
            return await self.get_positions(portfolio_id, filters=page_filters)
        return await self.get_positions_for_account(
            portfolio_id, account_id, filters=page_filters
        )
