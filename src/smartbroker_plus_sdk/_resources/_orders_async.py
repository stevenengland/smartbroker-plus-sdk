"""Orders resource — order calculation, placement, listing, and cancellation."""

from collections.abc import AsyncIterator
from typing import Literal, Optional, overload

from smartbroker_plus_sdk._models._orders import (
    CalculatedOrder,
    CalculatedRealtimeOrder,
    CalculationRealtimeResponse,
    CalculationResponse,
    Order,
    OrderRequest,
    RealtimeOrderRequest,
)
from smartbroker_plus_sdk._models._orders import (
    Orders as OrdersModel,
    OrdersV2 as OrdersV2Model,
)
from smartbroker_plus_sdk._models._common import OrderStateScope
from smartbroker_plus_sdk._resources._page_iteration import (
    check_iter_all_paging,
    iter_all_page_filters,
)
from smartbroker_plus_sdk._resources._orders_requests import (
    OrderListFilters,
    prepare_calculate,
    prepare_calculate_realtime,
    prepare_cancel,
    prepare_get,
    prepare_get_by_internal_id,
    prepare_list,
    prepare_place,
    prepare_place_realtime,
)
from smartbroker_plus_sdk._transport._http_transport import AsyncHttpTransport
from smartbroker_plus_sdk._transport._two_factor_guard import (
    AsyncTwoFactorGuardedHttpTransport,
)


class AsyncOrders:  # noqa: WPS214
    """Resource for the Orders API endpoints."""

    def __init__(
        self,
        http: AsyncHttpTransport,
        http_guard: AsyncTwoFactorGuardedHttpTransport,
    ) -> None:
        self._http = http
        self._http_guard = http_guard

    @overload
    async def list(
        self,
        portfolio_id: str,
        *,
        scope: OrderStateScope,
        filters: OrderListFilters,
        account_number: Optional[str] = ...,
        include_partial_executions: Literal[False] = ...,
    ) -> OrdersModel: ...

    @overload
    async def list(
        self,
        portfolio_id: str,
        *,
        scope: OrderStateScope,
        filters: OrderListFilters,
        account_number: Optional[str] = ...,
        include_partial_executions: Literal[True],
    ) -> OrdersV2Model: ...

    async def list(
        self,
        portfolio_id: str,
        *,
        scope: OrderStateScope,
        filters: OrderListFilters,
        account_number: Optional[str] = None,
        include_partial_executions: bool = False,
    ) -> OrdersModel | OrdersV2Model:
        """List orders by scope, optionally for a specific account or with partial-execution summaries.

        Args:
            portfolio_id: The portfolio identifier.
            scope: Filter for open, executed, or all orders.
            filters: Query filters (direction, states, pagination, etc.).
            account_number: Optional account number for account-scoped listing.
            include_partial_executions: When True, routes to v2 for the richer response.

        Returns:
            ``OrdersV2`` when ``include_partial_executions`` is True, else ``Orders``.
        """
        req, model = prepare_list(
            portfolio_id,
            scope=scope,
            filters=filters,
            account_number=account_number,
            include_partial_executions=include_partial_executions,
        )
        return await self._http.request(
            req.method,
            req.path,
            response_model=model,
            query_params=req.query_params,
        )

    @overload
    def iter_pages(
        self,
        portfolio_id: str,
        *,
        scope: OrderStateScope,
        filters: OrderListFilters,
        account_number: Optional[str] = ...,
        page_size: int = ...,
        include_partial_executions: Literal[False] = ...,
    ) -> AsyncIterator[OrdersModel]: ...

    @overload
    def iter_pages(
        self,
        portfolio_id: str,
        *,
        scope: OrderStateScope,
        filters: OrderListFilters,
        account_number: Optional[str] = ...,
        page_size: int = ...,
        include_partial_executions: Literal[True],
    ) -> AsyncIterator[OrdersV2Model]: ...

    @overload
    def iter_pages(  # noqa: WPS211
        self,
        portfolio_id: str,
        *,
        scope: OrderStateScope,
        filters: OrderListFilters,
        account_number: Optional[str] = ...,
        page_size: int = ...,
        include_partial_executions: bool,
    ) -> AsyncIterator[OrdersModel | OrdersV2Model]: ...

    async def iter_pages(  # noqa: WPS211
        self,
        portfolio_id: str,
        *,
        scope: OrderStateScope,
        filters: OrderListFilters,
        account_number: Optional[str] = None,
        page_size: int = 100,
        include_partial_executions: bool = False,
    ) -> AsyncIterator[OrdersModel | OrdersV2Model]:
        """Yield each response page of the listing, one request per page.

        Where :meth:`iter_all` flattens the listing to bare orders, this keeps
        the response objects, so per-page metadata survives iteration. With
        ``include_partial_executions`` set, that metadata includes the V2
        summaries map, which is per-response and therefore unreachable from a
        flat walk.

        The summaries map is not merged across pages: each yielded page carries
        its own. The vendor keys it by order number, so a caller wanting one map
        for the whole listing takes the dictionary union of the pages in
        iteration order — later pages win on a repeated order number, which is
        the same order the vendor served them in.

        Pages containing no items are never yielded; a listing whose last page
        is exactly full therefore ends without a trailing empty page. The walk
        stops on the reported total, or on an empty page when the response
        leaves the total unset.

        Args:
            portfolio_id: The portfolio identifier.
            scope: Filter for open, executed, or all orders.
            filters: Base query filters; must not have page_offset/page_size set.
            account_number: Optional account number for account-scoped listing.
            page_size: Number of items to fetch per page.
            include_partial_executions: When True, every page is read from the
                v2 path and carries the partial-execution summaries.

        A literal ``True``/``False`` narrows the yielded page type to
        ``OrdersV2``/``Orders``. A caller forwarding a runtime ``bool`` — a
        configuration setting threaded through, say — matches the fallback
        overload and gets the union, which is what the flag can produce when
        its value is not known statically.

        Yields:
            Each non-empty page of the listing: ``OrdersV2`` when
            ``include_partial_executions`` is True, else ``Orders``.

        Raises:
            ValueError: When filters.paging differs from the default Paging().
        """
        check_iter_all_paging(filters)
        page_ordinal = 1
        items_seen = 0
        while True:
            page_filters = iter_all_page_filters(
                filters, page_ordinal=page_ordinal, page_size=page_size
            )
            if include_partial_executions:
                page: OrdersModel | OrdersV2Model = await self.list(
                    portfolio_id,
                    scope=scope,
                    filters=page_filters,
                    account_number=account_number,
                    include_partial_executions=True,
                )
            else:
                page = await self.list(
                    portfolio_id,
                    scope=scope,
                    filters=page_filters,
                    account_number=account_number,
                )
            if not page.items:
                return
            yield page
            items_seen += len(page.items)
            if page.total is not None and items_seen >= page.total:
                return
            page_ordinal += 1

    async def iter_all(  # noqa: WPS211
        self,
        portfolio_id: str,
        *,
        scope: OrderStateScope,
        filters: OrderListFilters,
        account_number: Optional[str] = None,
        page_size: int = 100,
        include_partial_executions: bool = False,
    ) -> AsyncIterator[Order]:
        """Yield every Order across all pages, fetching page by page.

        A flattening of :meth:`iter_pages`, so the two surfaces cannot drift.
        The flag selects the request path; the enriched per-item fields ride on
        the order model itself, which is why the yielded type does not vary
        with it. Callers needing the per-response summaries map iterate pages
        instead.

        Args:
            portfolio_id: The portfolio identifier.
            scope: Filter for open, executed, or all orders.
            filters: Base query filters; must not have page_offset/page_size set.
            account_number: Optional account number for account-scoped listing.
            page_size: Number of items to fetch per page.
            include_partial_executions: When True, every page is read from the
                v2 path, enriching the yielded orders.

        Yields:
            Each order of the listing, in server order.

        Raises:
            ValueError: When filters.paging differs from the default Paging().
        """
        if include_partial_executions:
            pages: AsyncIterator[OrdersModel | OrdersV2Model] = self.iter_pages(
                portfolio_id,
                scope=scope,
                filters=filters,
                account_number=account_number,
                page_size=page_size,
                include_partial_executions=True,
            )
        else:
            pages = self.iter_pages(
                portfolio_id,
                scope=scope,
                filters=filters,
                account_number=account_number,
                page_size=page_size,
            )
        async for page in pages:
            for order in page.items:
                yield order

    async def get(
        self,
        portfolio_id: str,
        order_number: str,
        *,
        account_number: Optional[str] = None,
    ) -> OrdersModel:
        """Retrieve an order by number, optionally for a specific account.

        Args:
            portfolio_id: The portfolio identifier.
            order_number: The order number to retrieve.
            account_number: Optional account number for account-scoped retrieval.

        Returns:
            Orders wrapper (may contain multiple entries for partial executions).
        """
        req, model = prepare_get(
            portfolio_id, order_number, account_number=account_number
        )
        return await self._http.request(req.method, req.path, response_model=model)

    async def get_by_internal_id(
        self,
        portfolio_id: str,
        internal_id: int,
    ) -> Order:
        """Retrieve a single order by its internal id.

        The internal id is ``Order.id`` — the vendor's 64-bit identifier —
        not the order ``number`` that :meth:`get` takes.

        Args:
            portfolio_id: The portfolio identifier.
            internal_id: The order's internal id.

        Returns:
            The order itself, not a wrapper.

        Raises:
            ValueError: When portfolio_id is empty or path-unsafe.
        """
        req, model = prepare_get_by_internal_id(portfolio_id, internal_id)
        return await self._http.request(req.method, req.path, response_model=model)

    async def calculate(
        self,
        portfolio_id: str,
        request: OrderRequest,
    ) -> CalculationResponse:
        """Preview a basic order: fees, trade amount, and buying power.

        Args:
            portfolio_id: The portfolio identifier.
            request: Order parameters to calculate.

        Returns:
            Calculation response with order data and fee breakdown.
        """
        req, model = prepare_calculate(portfolio_id, request)
        return await self._http.request(
            req.method,
            req.path,
            response_model=model,
            json_body=req.json_body,
        )

    async def calculate_realtime(
        self,
        portfolio_id: str,
        request: RealtimeOrderRequest,
    ) -> CalculationRealtimeResponse:
        """Preview a realtime order with live price feed.

        Args:
            portfolio_id: The portfolio identifier.
            request: Realtime order parameters to calculate.

        Returns:
            Realtime calculation response with order data and fee breakdown.
        """
        req, model = prepare_calculate_realtime(portfolio_id, request)
        return await self._http.request(
            req.method,
            req.path,
            response_model=model,
            json_body=req.json_body,
        )

    async def place(
        self,
        portfolio_id: str,
        order_data: CalculatedOrder,
    ) -> Order:
        """Place a basic order with transparent 2FA token acquisition.

        Args:
            portfolio_id: The portfolio identifier.
            order_data: Calculated order data from a prior calculate call.

        Returns:
            The created order.

        Raises:
            TwoFactorError: When 2FA approval fails or times out.
        """
        req, model = prepare_place(portfolio_id, order_data)
        return await self._http_guard.request(
            req.method, req.path, response_model=model, json_body=req.json_body
        )

    async def place_realtime(
        self,
        portfolio_id: str,
        order_data: CalculatedRealtimeOrder,
        customer_id: Optional[str] = None,
    ) -> Order:
        """Place a realtime order with transparent 2FA token acquisition.

        Args:
            portfolio_id: The portfolio identifier.
            order_data: Calculated realtime order data from a prior calculate call.
            customer_id: Optional customer identifier.

        Returns:
            The created order.

        Raises:
            TwoFactorError: When 2FA approval fails or times out.
        """
        req, model = prepare_place_realtime(portfolio_id, order_data, customer_id)
        return await self._http_guard.request(
            req.method, req.path, response_model=model, json_body=req.json_body
        )

    async def cancel(
        self,
        portfolio_id: str,
        order_number: str,
    ) -> None:
        """Cancel an open order with transparent 2FA token acquisition.

        Args:
            portfolio_id: The portfolio identifier.
            order_number: The order number to cancel.

        Raises:
            TwoFactorError: When 2FA approval fails or times out.
            NotFoundError: When the order does not exist.
        """
        req, _ = prepare_cancel(portfolio_id, order_number)
        await self._http_guard.request_void(req.method, req.path)
