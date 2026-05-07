"""Orders resource — order calculation, placement, listing, and cancellation."""

import logging
from collections.abc import AsyncIterator, Awaitable, Iterator
from dataclasses import replace
from typing import Callable, Optional, TypeVar

from smartbroker_plus_sdk._error_mapping import (
    async_cascade_two_factor_request,
    cascade_two_factor_request,
)
from smartbroker_plus_sdk._models._orders import (
    CalculatedOrder,
    CalculatedRealtimeOrder,
    CalculationRealtimeResponse,
    CalculationResponse,
    Order,
    OrderRequest,
    Orders as OrdersModel,
    RealtimeOrderRequest,
)
from smartbroker_plus_sdk._models._common import OrderDirectionFilter, OrderStateScope
from smartbroker_plus_sdk._models._paging import Paging
from smartbroker_plus_sdk._resources._orders_requests import (
    OrderListFilters,
    build_calculate_realtime_request,
    build_calculate_request,
    build_cancel_request,
    build_get_order_request,
    build_list_orders_request,
    build_place_realtime_request,
    build_place_request,
)
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)
from smartbroker_plus_sdk._transport._two_factor_guard import (
    AsyncTwoFactorGuardedHttpTransport,
    TwoFactorGuardedHttpTransport,
)

logger = logging.getLogger(__name__)

_AsyncRefresher = Callable[[], Awaitable[object]]

_GuardedResult = TypeVar("_GuardedResult")


class Orders:
    """Sync resource for the Orders API endpoints."""

    def __init__(
        self,
        http: HttpTransport,
        http_guard: TwoFactorGuardedHttpTransport,
        bearer_is_stale: Optional[Callable[[], bool]] = None,
        bearer_refresher: Optional[Callable[[], object]] = None,
    ) -> None:
        self._http = http
        self._http_guard = http_guard
        self._bearer_is_stale = bearer_is_stale
        self._bearer_refresher = bearer_refresher

    def list(
        self,
        portfolio_id: str,
        *,
        scope: OrderStateScope,
        filters: OrderListFilters,
        account_number: Optional[str] = None,
        include_partial_executions: bool = False,
    ) -> OrdersModel:
        """List orders by scope, optionally for a specific account or with partial-execution summaries.

        Args:
            portfolio_id: The portfolio identifier.
            scope: Filter for open, executed, or all orders.
            filters: Query filters (direction, states, pagination, etc.).
            account_number: Optional account number for account-scoped listing.
            include_partial_executions: When True, routes to v2 for richer response.

        Returns:
            Paginated orders response.

        Raises:
            ValueError: When include_partial_executions=True and account_number is set.
        """
        logger.debug("Listing orders for portfolio %s", portfolio_id)
        req = build_list_orders_request(
            portfolio_id,
            scope=scope,
            filters=filters,
            account_number=account_number,
            include_partial_executions=include_partial_executions,
        )
        return self._http.request(
            req.method,
            req.path,
            response_model=OrdersModel,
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
        if filters.paging != Paging():
            raise ValueError(
                "iter_all manages pagination; filters.paging must be the default Paging()",
            )
        page_number = 1
        items_seen = 0
        while True:
            page_filters = replace(
                filters, paging=Paging(page_offset=page_number, page_size=page_size)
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
            if items_seen >= page.total or not page.items:
                return

    def find_by_id(
        self,
        portfolio_id: str,
        order_id: str,
        *,
        account_number: Optional[str] = None,
    ) -> Optional[Order]:
        """Fetch every page until the matching order is found, or None.

        Args:
            portfolio_id: The portfolio identifier.
            order_id: The order ID to search for.
            account_number: Optional account number for account-scoped listing.

        Returns:
            The matching Order, or None if not found.
        """
        filters = OrderListFilters(order_direction=OrderDirectionFilter.ALL)
        for order in self.iter_all(
            portfolio_id,
            scope=OrderStateScope.ALL,
            filters=filters,
            account_number=account_number,
        ):
            if str(order.id) == order_id:
                return order
        return None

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
        logger.debug("Getting order %s in portfolio %s", order_number, portfolio_id)
        req = build_get_order_request(
            portfolio_id, order_number, account_number=account_number
        )
        return self._http.request(req.method, req.path, response_model=OrdersModel)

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
        logger.debug("Calculating order for portfolio %s", portfolio_id)
        req = build_calculate_request(portfolio_id, request)
        return self._http.request(
            req.method,
            req.path,
            response_model=CalculationResponse,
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
        logger.debug("Calculating realtime order for portfolio %s", portfolio_id)
        req = build_calculate_realtime_request(portfolio_id, request)
        return self._http.request(
            req.method,
            req.path,
            response_model=CalculationRealtimeResponse,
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
        logger.debug("Placing order for portfolio %s", portfolio_id)
        req = build_place_request(portfolio_id, order_data)
        return self._guarded(
            lambda: self._http_guard.request(
                req.method, req.path, response_model=Order, json_body=req.json_body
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
        logger.debug("Placing realtime order for portfolio %s", portfolio_id)
        req = build_place_realtime_request(portfolio_id, order_data, customer_id)
        return self._guarded(
            lambda: self._http_guard.request(
                req.method, req.path, response_model=Order, json_body=req.json_body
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
        logger.debug("Cancelling order %s in portfolio %s", order_number, portfolio_id)
        req = build_cancel_request(portfolio_id, order_number)
        self._guarded(lambda: self._http_guard.request_void(req.method, req.path))

    def _guarded(self, attempt: Callable[[], _GuardedResult]) -> _GuardedResult:
        if self._bearer_is_stale is not None and self._bearer_refresher is not None:
            return cascade_two_factor_request(
                attempt, self._bearer_is_stale, self._bearer_refresher
            )
        return attempt()


class AsyncOrders:
    """Async resource for the Orders API endpoints."""

    def __init__(
        self,
        http: AsyncHttpTransport,
        http_guard: AsyncTwoFactorGuardedHttpTransport,
        bearer_is_stale: Optional[Callable[[], bool]] = None,
        bearer_refresher: Optional[_AsyncRefresher] = None,
    ) -> None:
        self._http = http
        self._http_guard = http_guard
        self._bearer_is_stale = bearer_is_stale
        self._bearer_refresher = bearer_refresher

    async def list(
        self,
        portfolio_id: str,
        *,
        scope: OrderStateScope,
        filters: OrderListFilters,
        account_number: Optional[str] = None,
        include_partial_executions: bool = False,
    ) -> OrdersModel:
        """List orders by scope, optionally for a specific account or with partial-execution summaries.

        Args:
            portfolio_id: The portfolio identifier.
            scope: Filter for open, executed, or all orders.
            filters: Query filters (direction, states, pagination, etc.).
            account_number: Optional account number for account-scoped listing.
            include_partial_executions: When True, routes to v2 for richer response.

        Returns:
            Paginated orders response.

        Raises:
            ValueError: When include_partial_executions=True and account_number is set.
        """
        logger.debug("Listing orders for portfolio %s", portfolio_id)
        req = build_list_orders_request(
            portfolio_id,
            scope=scope,
            filters=filters,
            account_number=account_number,
            include_partial_executions=include_partial_executions,
        )
        return await self._http.request(
            req.method,
            req.path,
            response_model=OrdersModel,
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
        if filters.paging != Paging():
            raise ValueError(
                "iter_all manages pagination; filters.paging must be the default Paging()",
            )
        page_number = 1
        items_seen = 0
        while True:
            page_filters = replace(
                filters, paging=Paging(page_offset=page_number, page_size=page_size)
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
            if items_seen >= page.total or not page.items:
                return

    async def find_by_id(
        self,
        portfolio_id: str,
        order_id: str,
        *,
        account_number: Optional[str] = None,
    ) -> Optional[Order]:
        """Fetch every page until the matching order is found, or None.

        Args:
            portfolio_id: The portfolio identifier.
            order_id: The order ID to search for.
            account_number: Optional account number for account-scoped listing.

        Returns:
            The matching Order, or None if not found.
        """
        filters = OrderListFilters(order_direction=OrderDirectionFilter.ALL)
        async for order in self.iter_all(
            portfolio_id,
            scope=OrderStateScope.ALL,
            filters=filters,
            account_number=account_number,
        ):
            if str(order.id) == order_id:
                return order
        return None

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
        logger.debug("Getting order %s in portfolio %s", order_number, portfolio_id)
        req = build_get_order_request(
            portfolio_id, order_number, account_number=account_number
        )
        return await self._http.request(
            req.method, req.path, response_model=OrdersModel
        )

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
        logger.debug("Calculating order for portfolio %s", portfolio_id)
        req = build_calculate_request(portfolio_id, request)
        return await self._http.request(
            req.method,
            req.path,
            response_model=CalculationResponse,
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
        logger.debug("Calculating realtime order for portfolio %s", portfolio_id)
        req = build_calculate_realtime_request(portfolio_id, request)
        return await self._http.request(
            req.method,
            req.path,
            response_model=CalculationRealtimeResponse,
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
        logger.debug("Placing order for portfolio %s", portfolio_id)
        req = build_place_request(portfolio_id, order_data)
        return await self._guarded(
            lambda: self._http_guard.request(
                req.method, req.path, response_model=Order, json_body=req.json_body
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
        logger.debug("Placing realtime order for portfolio %s", portfolio_id)
        req = build_place_realtime_request(portfolio_id, order_data, customer_id)
        return await self._guarded(
            lambda: self._http_guard.request(
                req.method, req.path, response_model=Order, json_body=req.json_body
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
        logger.debug("Cancelling order %s in portfolio %s", order_number, portfolio_id)
        req = build_cancel_request(portfolio_id, order_number)
        await self._guarded(lambda: self._http_guard.request_void(req.method, req.path))

    async def _guarded(
        self, attempt: Callable[[], Awaitable[_GuardedResult]]
    ) -> _GuardedResult:
        if self._bearer_is_stale is not None and self._bearer_refresher is not None:
            return await async_cascade_two_factor_request(
                attempt, self._bearer_is_stale, self._bearer_refresher
            )
        return await attempt()
