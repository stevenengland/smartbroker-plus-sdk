"""Orders resource — order calculation, placement, listing, and cancellation."""

import logging
from typing import Optional

from smartbroker_plus_api._models._orders import (
    CalculatedOrder,
    CalculatedRealtimeOrder,
    CalculationRealtimeResponse,
    CalculationResponse,
    Order,
    OrderRequest,
    Orders as OrdersModel,
    RealtimeOrderRequest,
)
from smartbroker_plus_api._models._common import OrderStateScope
from smartbroker_plus_api._resources import _orders_requests as _req
from smartbroker_plus_api._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)
from smartbroker_plus_api._transport._two_factor_guard import (
    AsyncTwoFactorGuardedHttpTransport,
    TwoFactorGuardedHttpTransport,
)


logger = logging.getLogger(__name__)

_GET = "GET"
_POST = "POST"
_DELETE = "DELETE"


class Orders:
    """Sync resource for the Orders API endpoints."""

    def __init__(
        self,
        http: HttpTransport,
        http_guard: TwoFactorGuardedHttpTransport,
    ) -> None:
        self._http = http
        self._http_guard = http_guard

    def list(
        self,
        portfolio_id: str,
        *,
        scope: OrderStateScope,
        filters: _req.OrderListFilters,
        account_id: Optional[str] = None,
        include_partial_executions: bool = False,
    ) -> OrdersModel:
        """List orders by scope, optionally for a specific account or with partial-execution summaries.

        Args:
            portfolio_id: The portfolio identifier.
            scope: Filter for open, executed, or all orders.
            filters: Query filters (direction, states, pagination, etc.).
            account_id: Optional account identifier for account-scoped listing.
            include_partial_executions: When True, routes to v2 for richer response.

        Returns:
            Paginated orders response.

        Raises:
            ValueError: When include_partial_executions=True and account_id is set.
        """
        path = _req.list_orders_path(
            portfolio_id,
            scope=scope,
            account_id=account_id,
            include_partial_executions=include_partial_executions,
        )
        return self._http.request(
            _GET,
            path,
            response_model=OrdersModel,
            query_params=_req.build_list_params(filters),
        )

    def get(
        self,
        portfolio_id: str,
        order_number: str,
        *,
        account_id: Optional[str] = None,
    ) -> OrdersModel:
        """Retrieve an order by number, optionally for a specific account.

        Args:
            portfolio_id: The portfolio identifier.
            order_number: The order number to retrieve.
            account_id: Optional account identifier for account-scoped retrieval.

        Returns:
            Orders wrapper (may contain multiple entries for partial executions).
        """
        return self._http.request(
            _GET,
            _req.get_order_path(portfolio_id, order_number, account_id),
            response_model=OrdersModel,
        )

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
        return self._http.request(
            _POST,
            _req.calculate_basic_path(portfolio_id),
            response_model=CalculationResponse,
            json_body=_req.serialize_order_request(request),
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
        return self._http.request(
            _POST,
            _req.calculate_realtime_path(portfolio_id),
            response_model=CalculationRealtimeResponse,
            json_body=_req.serialize_realtime_request(request),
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
        return self._http_guard.request(
            _POST,
            _req.create_basic_path(portfolio_id),
            response_model=Order,
            json_body=_req.serialize_calculated(order_data),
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
        return self._http_guard.request(
            _POST,
            _req.create_realtime_path(portfolio_id),
            response_model=Order,
            json_body=_req.serialize_calculated_realtime(order_data, customer_id),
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
        self._http_guard.request_void(
            _DELETE, _req.get_order_path(portfolio_id, order_number)
        )


class AsyncOrders:
    """Async resource for the Orders API endpoints."""

    def __init__(
        self,
        http: AsyncHttpTransport,
        http_guard: AsyncTwoFactorGuardedHttpTransport,
    ) -> None:
        self._http = http
        self._http_guard = http_guard

    async def list(
        self,
        portfolio_id: str,
        *,
        scope: OrderStateScope,
        filters: _req.OrderListFilters,
        account_id: Optional[str] = None,
        include_partial_executions: bool = False,
    ) -> OrdersModel:
        """List orders by scope, optionally for a specific account or with partial-execution summaries.

        Args:
            portfolio_id: The portfolio identifier.
            scope: Filter for open, executed, or all orders.
            filters: Query filters (direction, states, pagination, etc.).
            account_id: Optional account identifier for account-scoped listing.
            include_partial_executions: When True, routes to v2 for richer response.

        Returns:
            Paginated orders response.

        Raises:
            ValueError: When include_partial_executions=True and account_id is set.
        """
        path = _req.list_orders_path(
            portfolio_id,
            scope=scope,
            account_id=account_id,
            include_partial_executions=include_partial_executions,
        )
        return await self._http.request(
            _GET,
            path,
            response_model=OrdersModel,
            query_params=_req.build_list_params(filters),
        )

    async def get(
        self,
        portfolio_id: str,
        order_number: str,
        *,
        account_id: Optional[str] = None,
    ) -> OrdersModel:
        """Retrieve an order by number, optionally for a specific account.

        Args:
            portfolio_id: The portfolio identifier.
            order_number: The order number to retrieve.
            account_id: Optional account identifier for account-scoped retrieval.

        Returns:
            Orders wrapper (may contain multiple entries for partial executions).
        """
        return await self._http.request(
            _GET,
            _req.get_order_path(portfolio_id, order_number, account_id),
            response_model=OrdersModel,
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
        return await self._http.request(
            _POST,
            _req.calculate_basic_path(portfolio_id),
            response_model=CalculationResponse,
            json_body=_req.serialize_order_request(request),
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
        return await self._http.request(
            _POST,
            _req.calculate_realtime_path(portfolio_id),
            response_model=CalculationRealtimeResponse,
            json_body=_req.serialize_realtime_request(request),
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
        return await self._http_guard.request(
            _POST,
            _req.create_basic_path(portfolio_id),
            response_model=Order,
            json_body=_req.serialize_calculated(order_data),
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
        return await self._http_guard.request(
            _POST,
            _req.create_realtime_path(portfolio_id),
            response_model=Order,
            json_body=_req.serialize_calculated_realtime(order_data, customer_id),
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
        await self._http_guard.request_void(
            _DELETE, _req.get_order_path(portfolio_id, order_number)
        )
