"""Positions resource — list portfolio positions."""

import logging
from collections.abc import AsyncIterator, Iterator
from dataclasses import replace
from typing import Optional

from smartbroker_plus_sdk._models._paging import Paging
from smartbroker_plus_sdk._models._positions import (
    Position,
    Positions as PositionsModel,
)
from smartbroker_plus_sdk._resources._positions_requests import (
    PositionListFilters,
    build_list_positions_for_account_request,
    build_list_positions_request,
)
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)

logger = logging.getLogger(__name__)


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
        req = build_list_positions_request(portfolio_id, filters)
        return self._http.request(
            req.method,
            req.path,
            response_model=PositionsModel,
            query_params=req.query_params,
        )

    def get_positions_for_account(
        self,
        portfolio_id: str,
        account_number: str,
        *,
        filters: Optional[PositionListFilters] = None,
    ) -> PositionsModel:
        """List positions for a specific account of a portfolio.

        Args:
            portfolio_id: The portfolio identifier.
            account_number: The account number (e.g. from ``SecurityAccount`` or ``CryptoAccount``).
            filters: Optional pagination and sorting parameters.

        Returns:
            Paginated positions response.
        """
        logger.debug(
            "Listing positions for portfolio %s, account %s",
            portfolio_id,
            account_number,
        )
        req = build_list_positions_for_account_request(
            portfolio_id, account_number, filters
        )
        return self._http.request(
            req.method,
            req.path,
            response_model=PositionsModel,
            query_params=req.query_params,
        )

    def iter_all(
        self,
        portfolio_id: str,
        *,
        filters: Optional[PositionListFilters] = None,
        account_number: Optional[str] = None,
        page_size: int = 100,
    ) -> Iterator[Position]:
        """Yield every Position across all pages.

        Args:
            portfolio_id: The portfolio identifier.
            filters: Base query filters; must not have page_offset/page_size set.
            account_number: Optional account number for account-scoped listing.
            page_size: Number of items to fetch per page.

        Raises:
            ValueError: When filters.page_offset or filters.page_size is set.
        """
        base = filters or PositionListFilters()
        if filters is not None and filters.paging != Paging():
            raise ValueError(
                "iter_all manages pagination; filters must not preset paging "
                "(page_offset/page_size are managed automatically)",
            )
        page_num = 1
        total_seen = 0
        while True:
            page = self._fetch_page(
                portfolio_id,
                account_number,
                replace(base, paging=Paging(page_offset=page_num, page_size=page_size)),
            )
            yield from page.items
            total_seen += len(page.items)
            page_num += 1
            if total_seen >= page.total or not page.items:
                return

    def find_by_id(
        self,
        portfolio_id: str,
        isin: str,
        *,
        account_number: Optional[str] = None,
    ) -> Optional[Position]:
        """Fetch every page until the matching position is found, or None.

        Args:
            portfolio_id: The portfolio identifier.
            isin: The position ISIN to search for.
            account_number: Optional account number for account-scoped listing.

        Returns:
            The matching Position, or None if not found.
        """
        for position in self.iter_all(portfolio_id, account_number=account_number):
            if position.isin == isin:
                return position
        return None

    def _fetch_page(
        self,
        portfolio_id: str,
        account_number: Optional[str],
        page_filters: PositionListFilters,
    ) -> PositionsModel:
        if account_number is None:
            return self.get_positions(portfolio_id, filters=page_filters)
        return self.get_positions_for_account(
            portfolio_id, account_number, filters=page_filters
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
        req = build_list_positions_request(portfolio_id, filters)
        return await self._http.request(
            req.method,
            req.path,
            response_model=PositionsModel,
            query_params=req.query_params,
        )

    async def get_positions_for_account(
        self,
        portfolio_id: str,
        account_number: str,
        *,
        filters: Optional[PositionListFilters] = None,
    ) -> PositionsModel:
        """List positions for a specific account of a portfolio.

        Args:
            portfolio_id: The portfolio identifier.
            account_number: The account number (e.g. from ``SecurityAccount`` or ``CryptoAccount``).
            filters: Optional pagination and sorting parameters.

        Returns:
            Paginated positions response.
        """
        logger.debug(
            "Listing positions for portfolio %s, account %s",
            portfolio_id,
            account_number,
        )
        req = build_list_positions_for_account_request(
            portfolio_id, account_number, filters
        )
        return await self._http.request(
            req.method,
            req.path,
            response_model=PositionsModel,
            query_params=req.query_params,
        )

    async def iter_all(
        self,
        portfolio_id: str,
        *,
        filters: Optional[PositionListFilters] = None,
        account_number: Optional[str] = None,
        page_size: int = 100,
    ) -> AsyncIterator[Position]:
        """Yield every Position across all pages.

        Args:
            portfolio_id: The portfolio identifier.
            filters: Base query filters; must not have page_offset/page_size set.
            account_number: Optional account number for account-scoped listing.
            page_size: Number of items to fetch per page.

        Raises:
            ValueError: When filters.page_offset or filters.page_size is set.
        """
        base = filters or PositionListFilters()
        if filters is not None and filters.paging != Paging():
            raise ValueError(
                "iter_all manages pagination; filters must not preset paging "
                "(page_offset/page_size are managed automatically)",
            )
        page_num = 1
        total_seen = 0
        while True:
            page = await self._fetch_page(
                portfolio_id,
                account_number,
                replace(base, paging=Paging(page_offset=page_num, page_size=page_size)),
            )
            for position in page.items:
                yield position
            total_seen += len(page.items)
            page_num += 1
            if total_seen >= page.total or not page.items:
                return

    async def find_by_id(
        self,
        portfolio_id: str,
        isin: str,
        *,
        account_number: Optional[str] = None,
    ) -> Optional[Position]:
        """Fetch every page until the matching position is found, or None.

        Args:
            portfolio_id: The portfolio identifier.
            isin: The position ISIN to search for.
            account_number: Optional account number for account-scoped listing.

        Returns:
            The matching Position, or None if not found.
        """
        async for position in self.iter_all(
            portfolio_id, account_number=account_number
        ):
            if position.isin == isin:
                return position
        return None

    async def _fetch_page(
        self,
        portfolio_id: str,
        account_number: Optional[str],
        page_filters: PositionListFilters,
    ) -> PositionsModel:
        if account_number is None:
            return await self.get_positions(portfolio_id, filters=page_filters)
        return await self.get_positions_for_account(
            portfolio_id, account_number, filters=page_filters
        )
