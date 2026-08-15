# GENERATED FROM _positions_async.py — DO NOT EDIT.
# Run `python tools/unasync.py` to regenerate after editing the source.
"""Positions resource — list portfolio positions."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Optional

from smartbroker_plus_sdk._models._positions import (
    Position,
    Positions as PositionsModel,
)
from smartbroker_plus_sdk._resources._page_iteration import (
    check_iter_all_paging,
    iter_all_page_filters,
)
from smartbroker_plus_sdk._resources._positions_requests import (
    PositionListFilters,
    prepare_get_positions,
    prepare_get_positions_for_account,
)
from smartbroker_plus_sdk._transport._http_transport import HttpTransport


class Positions:
    """Resource for the Positions API endpoints."""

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
        req, model = prepare_get_positions(portfolio_id, filters=filters)
        return self._http.request(
            req.method,
            req.path,
            response_model=model,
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
        req, model = prepare_get_positions_for_account(
            portfolio_id, account_number, filters=filters
        )
        return self._http.request(
            req.method,
            req.path,
            response_model=model,
            query_params=req.query_params,
        )

    def iter_pages(
        self,
        portfolio_id: str,
        *,
        filters: Optional[PositionListFilters] = None,
        account_number: Optional[str] = None,
        page_size: int = 100,
    ) -> Iterator[PositionsModel]:
        """Yield each response page of the listing, one request per page.

        Where :meth:`iter_all` flattens the listing to bare positions, this
        keeps the response objects, so the per-page ``size`` and ``total`` a
        flat walk discards stay readable.

        Pages containing no items are never yielded; a listing whose last page
        is exactly full therefore ends without a trailing empty page. The walk
        stops once the reported total has been seen, or on an empty page when
        the total outruns what the server actually serves.

        Args:
            portfolio_id: The portfolio identifier.
            filters: Base query filters; must not have page_offset/page_size set.
            account_number: Optional account number for account-scoped listing.
            page_size: Number of items to fetch per page.

        Yields:
            Each non-empty page of the listing, in server order.

        Raises:
            ValueError: When filters.page_offset or filters.page_size is set.
        """
        base = filters or PositionListFilters()
        check_iter_all_paging(base)
        page_ordinal = 1
        total_seen = 0
        while True:
            page = self._fetch_page(
                portfolio_id,
                account_number,
                iter_all_page_filters(
                    base, page_ordinal=page_ordinal, page_size=page_size
                ),
            )
            if not page.items:
                return
            yield page
            total_seen += len(page.items)
            if total_seen >= page.total:
                return
            page_ordinal += 1

    def iter_all(
        self,
        portfolio_id: str,
        *,
        filters: Optional[PositionListFilters] = None,
        account_number: Optional[str] = None,
        page_size: int = 100,
    ) -> Iterator[Position]:
        """Yield every Position across all pages.

        A flattening of :meth:`iter_pages`, so the two surfaces cannot drift.

        Args:
            portfolio_id: The portfolio identifier.
            filters: Base query filters; must not have page_offset/page_size set.
            account_number: Optional account number for account-scoped listing.
            page_size: Number of items to fetch per page.

        Yields:
            Each position of the listing, in server order.

        Raises:
            ValueError: When filters.page_offset or filters.page_size is set.
        """
        pages = self.iter_pages(
            portfolio_id,
            filters=filters,
            account_number=account_number,
            page_size=page_size,
        )
        for page in pages:
            for position in page.items:
                yield position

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
