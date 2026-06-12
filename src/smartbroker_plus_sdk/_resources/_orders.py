"""Orders resource — order calculation, placement, listing, and cancellation."""

from collections.abc import AsyncIterator, Awaitable, Iterator
from typing import Callable, Literal, Optional, overload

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
from smartbroker_plus_sdk._resources._guarded_resource import (
    AsyncGuardedResourceMixin,
    GuardedResourceMixin,
)
from smartbroker_plus_sdk._resources._orders_requests import (
    OrderListFilters,
    check_iter_all_paging,
    iter_all_page_filters,
    prepare_calculate,
    prepare_calculate_realtime,
    prepare_cancel,
    prepare_get,
    prepare_list,
    prepare_place,
    prepare_place_realtime,
)
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)
from smartbroker_plus_sdk._transport._two_factor_guard import (
    AsyncTwoFactorGuardedHttpTransport,
    TwoFactorGuardedHttpTransport,
)

_AsyncRefresher = Callable[[], Awaitable[object]]


class Orders(GuardedResourceMixin):
    """Sync resource for the Orders API endpoints."""

    def __init__(
        self,
        http: HttpTransport,
        http_guard: TwoFactorGuardedHttpTransport,
        bearer_is_stale: Optional[Callable[[], bool]] = None,
        bearer_refresher: Optional[Callable[[], object]] = None,
    ) -> None:
        super().__init__(http_guard, bearer_is_stale, bearer_refresher)
        self._http = http

    @overload
    def list(
        self,
        portfolio_id: str,
        *,
        scope: OrderStateScope,
        filters: OrderListFilters,
        account_number: Optional[str] = ...,
        include_partial_executions: Literal[False] = ...,
    ) -> OrdersModel: ...

    @overload
    def list(
        self,
        portfolio_id: str,
        *,
        scope: OrderStateScope,
        filters: OrderListFilters,
        account_number: Optional[str] = ...,
        include_partial_executions: Literal[True],
    ) -> OrdersV2Model: ...

    def list(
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
        return self._http.request(
            req.method,
            req.path,
            response_model=model,
            query_params=req.query_params,
        )

    def iter_all(
        self,
        portfolio_id: str,
        *,
        scope: OrderStateScope,
        filters: OrderListFilters,
        account_number: Optional[str] = None,
        page_size: int = 100,
    ) -> Iterator[Order]:
        """Yield every Order across all pages, fetching page by page.

        Args:
            portfolio_id: The portfolio identifier.
            scope: Filter for open, executed, or all orders.
            filters: Base query filters; must not have page_offset/page_size set.
            account_number: Optional account number for account-scoped listing.
            page_size: Number of items to fetch per page.

        Raises:
            ValueError: When filters.paging differs from the default Paging().
        """
        check_iter_all_paging(filters)
        page_number = 1
        items_seen = 0
        while True:
            page_filters = iter_all_page_filters(
                filters, page_number=page_number, page_size=page_size
            )
            page = self.list(
                portfolio_id,
                scope=scope,
                filters=page_filters,
                account_number=account_number,
            )
            yield from page.items
            items_seen += len(page.items)
            page_number += 1
            if (page.total is not None and items_seen >= page.total) or not page.items:
                return

    def get(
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
        return self._http.request(req.method, req.path, response_model=model)

    def calculate(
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
        return self._http.request(
            req.method,
            req.path,
            response_model=model,
            json_body=req.json_body,
        )

    def calculate_realtime(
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
        return self._http.request(
            req.method,
            req.path,
            response_model=model,
            json_body=req.json_body,
        )

    def place(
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
        return self._guarded(
            lambda: self._http_guard.request(
                req.method, req.path, response_model=model, json_body=req.json_body
            )
        )

    def place_realtime(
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
        return self._guarded(
            lambda: self._http_guard.request(
                req.method, req.path, response_model=model, json_body=req.json_body
            )
        )

    def cancel(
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
        self._guarded(lambda: self._http_guard.request_void(req.method, req.path))


class AsyncOrders(AsyncGuardedResourceMixin):
    """Async resource for the Orders API endpoints."""

    def __init__(
        self,
        http: AsyncHttpTransport,
        http_guard: AsyncTwoFactorGuardedHttpTransport,
        bearer_is_stale: Optional[Callable[[], bool]] = None,
        bearer_refresher: Optional[_AsyncRefresher] = None,
    ) -> None:
        super().__init__(http_guard, bearer_is_stale, bearer_refresher)
        self._http = http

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

    async def iter_all(
        self,
        portfolio_id: str,
        *,
        scope: OrderStateScope,
        filters: OrderListFilters,
        account_number: Optional[str] = None,
        page_size: int = 100,
    ) -> AsyncIterator[Order]:
        """Yield every Order across all pages, fetching page by page.

        Args:
            portfolio_id: The portfolio identifier.
            scope: Filter for open, executed, or all orders.
            filters: Base query filters; must not have page_offset/page_size set.
            account_number: Optional account number for account-scoped listing.
            page_size: Number of items to fetch per page.

        Raises:
            ValueError: When filters.paging differs from the default Paging().
        """
        check_iter_all_paging(filters)
        page_number = 1
        items_seen = 0
        while True:
            page_filters = iter_all_page_filters(
                filters, page_number=page_number, page_size=page_size
            )
            page = await self.list(
                portfolio_id,
                scope=scope,
                filters=page_filters,
                account_number=account_number,
            )
            for order in page.items:
                yield order
            items_seen += len(page.items)
            page_number += 1
            if (page.total is not None and items_seen >= page.total) or not page.items:
                return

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
        return await self._guarded(
            lambda: self._http_guard.request(
                req.method, req.path, response_model=model, json_body=req.json_body
            )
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
        return await self._guarded(
            lambda: self._http_guard.request(
                req.method, req.path, response_model=model, json_body=req.json_body
            )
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
        await self._guarded(lambda: self._http_guard.request_void(req.method, req.path))
