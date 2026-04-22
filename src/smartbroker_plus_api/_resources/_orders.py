"""Orders resource — order calculation, placement, and listing."""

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
from smartbroker_plus_api._resources._validation import validate_path_segment
from smartbroker_plus_api._models._common import OrderStateScope
from smartbroker_plus_api._resources import _orders_requests as _req
from smartbroker_plus_api._resources._orders_common import (
    OrderListFilters as OrderListFilters,
    build_list_params,
)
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
_PORTFOLIO_ID_LABEL = "portfolio_id"
_OPEN = "open"
_EXECUTED = "executed"
_ALL = "all"
_MASK_VISIBLE = 4


def _mask_id(raw_id: str) -> str:
    if len(raw_id) <= _MASK_VISIBLE:
        return "***"
    return f"***{raw_id[-_MASK_VISIBLE:]}"


def _log_account(msg: str, *args: str, account_id: str) -> None:
    logger.debug(msg, *args, _mask_id(account_id))


def _calculate_basic_path(portfolio_id: str) -> str:
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    return f"/v1/portfolios/{portfolio_id}/orders/calculate/basic"


def _calculate_realtime_path(portfolio_id: str) -> str:
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    return f"/v1/portfolios/{portfolio_id}/orders/calculate/realtime"


def _create_basic_path(portfolio_id: str) -> str:
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    return f"/v1/portfolios/{portfolio_id}/orders/create/basic"


def _create_realtime_path(portfolio_id: str) -> str:
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    return f"/v1/portfolios/{portfolio_id}/orders/create/realtime"


def _serialize(request: OrderRequest | RealtimeOrderRequest) -> dict[str, object]:
    return request.model_dump(by_alias=True, exclude_none=True)


def _serialize_calculated(order_data: CalculatedOrder) -> dict[str, object]:
    return {"orderData": order_data.model_dump(by_alias=True, exclude_none=True)}


def _serialize_calculated_realtime(
    order_data: CalculatedRealtimeOrder,
    customer_id: Optional[str] = None,
) -> dict[str, object]:
    body: dict[str, object] = {
        "orderData": order_data.model_dump(by_alias=True, exclude_none=True),
    }
    if customer_id is not None:
        body["customerId"] = customer_id
    return body


def _get_order_path(
    portfolio_id: str,
    order_number: str,
    account_id: Optional[str] = None,
) -> str:
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    validate_path_segment(order_number, "order_number")
    if account_id is not None:
        validate_path_segment(account_id, "account_id")
        return (
            f"/v1/portfolios/{portfolio_id}"
            f"/account/{account_id}/orders/{order_number}"
        )
    return f"/v1/portfolios/{portfolio_id}/orders/{order_number}"


def _list_orders_path(
    portfolio_id: str,
    segment: str,
    account_id: Optional[str] = None,
) -> str:
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    if account_id is not None:
        validate_path_segment(account_id, "account_id")
        return (
            f"/v1/portfolios/{portfolio_id}" f"/account/{account_id}/orders/{segment}"
        )
    return f"/v1/portfolios/{portfolio_id}/orders/{segment}"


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

    def calculate_order(
        self,
        portfolio_id: str,
        request: OrderRequest,
    ) -> CalculationResponse:
        """Calculate a basic order (preview fees, trade amount, buying power).

        Args:
            portfolio_id: The portfolio identifier.
            request: Order parameters to calculate.

        Returns:
            Calculation response with order data and fee breakdown.
        """
        logger.debug("Calculating order for portfolio %s", portfolio_id)
        return self._http.request(
            _POST,
            _calculate_basic_path(portfolio_id),
            response_model=CalculationResponse,
            json_body=_serialize(request),
        )

    def calculate_realtime_order(
        self,
        portfolio_id: str,
        request: RealtimeOrderRequest,
    ) -> CalculationRealtimeResponse:
        """Calculate a realtime order.

        Args:
            portfolio_id: The portfolio identifier.
            request: Realtime order parameters to calculate.

        Returns:
            Realtime calculation response with order data and fee breakdown.
        """
        logger.debug("Calculating realtime order for portfolio %s", portfolio_id)
        return self._http.request(
            _POST,
            _calculate_realtime_path(portfolio_id),
            response_model=CalculationRealtimeResponse,
            json_body=_serialize(request),
        )

    def get_order(
        self,
        portfolio_id: str,
        order_number: str,
    ) -> OrdersModel:
        """Retrieve a specific order by number.

        Args:
            portfolio_id: The portfolio identifier.
            order_number: The order number to retrieve.

        Returns:
            Orders wrapper (may contain multiple entries for partial executions).
        """
        logger.debug("Getting order %s for portfolio %s", order_number, portfolio_id)
        return self._http.request(
            _GET,
            _get_order_path(portfolio_id, order_number),
            response_model=OrdersModel,
        )

    def get_order_for_account(
        self,
        portfolio_id: str,
        order_number: str,
        account_id: str,
    ) -> OrdersModel:
        """Retrieve a specific order by number for a specific account.

        Args:
            portfolio_id: The portfolio identifier.
            order_number: The order number to retrieve.
            account_id: The account identifier (e.g. crypto account).

        Returns:
            Orders wrapper (may contain multiple entries for partial executions).
        """
        _log_account(
            "Getting order %s for portfolio %s, account %s",
            order_number,
            portfolio_id,
            account_id=account_id,
        )
        return self._http.request(
            _GET,
            _get_order_path(portfolio_id, order_number, account_id),
            response_model=OrdersModel,
        )

    def get_open_orders(
        self,
        portfolio_id: str,
        filters: OrderListFilters,
    ) -> OrdersModel:
        """List open orders for a portfolio.

        Args:
            portfolio_id: The portfolio identifier.
            filters: Query filters (direction, states, pagination, etc.).

        Returns:
            Paginated orders response.
        """
        logger.debug("Listing open orders for portfolio %s", portfolio_id)
        return self._list_orders(portfolio_id, _OPEN, filters)

    def get_executed_orders(
        self,
        portfolio_id: str,
        filters: OrderListFilters,
    ) -> OrdersModel:
        """List executed orders for a portfolio.

        Args:
            portfolio_id: The portfolio identifier.
            filters: Query filters (direction, states, pagination, etc.).

        Returns:
            Paginated orders response.
        """
        logger.debug("Listing executed orders for portfolio %s", portfolio_id)
        return self._list_orders(portfolio_id, _EXECUTED, filters)

    def get_open_and_executed_orders(
        self,
        portfolio_id: str,
        filters: OrderListFilters,
    ) -> OrdersModel:
        """List all orders (open and executed) for a portfolio.

        Args:
            portfolio_id: The portfolio identifier.
            filters: Query filters (direction, states, pagination, etc.).

        Returns:
            Paginated orders response.
        """
        logger.debug("Listing all orders for portfolio %s", portfolio_id)
        return self._list_orders(portfolio_id, _ALL, filters)

    def get_open_orders_for_account(
        self,
        portfolio_id: str,
        account_id: str,
        filters: OrderListFilters,
    ) -> OrdersModel:
        """List open orders for a specific account.

        Args:
            portfolio_id: The portfolio identifier.
            account_id: The account identifier (e.g. crypto account).
            filters: Query filters (direction, states, pagination, etc.).

        Returns:
            Paginated orders response.
        """
        _log_account(
            "Listing open orders for portfolio %s, account %s",
            portfolio_id,
            account_id=account_id,
        )
        return self._list_orders(portfolio_id, _OPEN, filters, account_id)

    def get_executed_orders_for_account(
        self,
        portfolio_id: str,
        account_id: str,
        filters: OrderListFilters,
    ) -> OrdersModel:
        """List executed orders for a specific account.

        Args:
            portfolio_id: The portfolio identifier.
            account_id: The account identifier (e.g. crypto account).
            filters: Query filters (direction, states, pagination, etc.).

        Returns:
            Paginated orders response.
        """
        _log_account(
            "Listing executed orders for portfolio %s, account %s",
            portfolio_id,
            account_id=account_id,
        )
        return self._list_orders(portfolio_id, _EXECUTED, filters, account_id)

    def get_open_and_executed_orders_for_account(
        self,
        portfolio_id: str,
        account_id: str,
        filters: OrderListFilters,
    ) -> OrdersModel:
        """List all orders (open and executed) for a specific account.

        Args:
            portfolio_id: The portfolio identifier.
            account_id: The account identifier (e.g. crypto account).
            filters: Query filters (direction, states, pagination, etc.).

        Returns:
            Paginated orders response.
        """
        _log_account(
            "Listing all orders for portfolio %s, account %s",
            portfolio_id,
            account_id=account_id,
        )
        return self._list_orders(portfolio_id, _ALL, filters, account_id)

    def create_basic_order(
        self,
        portfolio_id: str,
        order_data: CalculatedOrder,
    ) -> Order:
        """Create a basic order with transparent 2FA token acquisition.

        Args:
            portfolio_id: The portfolio identifier.
            order_data: Calculated order data from a prior calculate call.

        Returns:
            The created order.

        Raises:
            TwoFactorError: When 2FA approval fails or times out.
        """
        logger.debug("Creating basic order for portfolio %s", portfolio_id)
        return self._http_guard.request(
            _POST,
            _create_basic_path(portfolio_id),
            response_model=Order,
            json_body=_serialize_calculated(order_data),
        )

    def create_realtime_order(
        self,
        portfolio_id: str,
        order_data: CalculatedRealtimeOrder,
        customer_id: Optional[str] = None,
    ) -> Order:
        """Create a realtime order with transparent 2FA token acquisition.

        Args:
            portfolio_id: The portfolio identifier.
            order_data: Calculated realtime order data from a prior calculate call.
            customer_id: Optional customer identifier.

        Returns:
            The created order.

        Raises:
            TwoFactorError: When 2FA approval fails or times out.
        """
        logger.debug("Creating realtime order for portfolio %s", portfolio_id)
        return self._http_guard.request(
            _POST,
            _create_realtime_path(portfolio_id),
            response_model=Order,
            json_body=_serialize_calculated_realtime(order_data, customer_id),
        )

    def cancel_order(
        self,
        portfolio_id: str,
        order_number: str,
    ) -> None:
        """Cancel an order with transparent 2FA token acquisition.

        Args:
            portfolio_id: The portfolio identifier.
            order_number: The order number to cancel.

        Raises:
            TwoFactorError: When 2FA approval fails or times out.
            NotFoundError: When the order does not exist.
        """
        logger.debug("Cancelling order %s for portfolio %s", order_number, portfolio_id)
        path = _get_order_path(portfolio_id, order_number)
        self._http_guard.request_void(_DELETE, path)

    def _list_orders(
        self,
        portfolio_id: str,
        segment: str,
        filters: OrderListFilters,
        account_id: Optional[str] = None,
    ) -> OrdersModel:
        return self._http.request(
            _GET,
            _list_orders_path(portfolio_id, segment, account_id),
            response_model=OrdersModel,
            query_params=build_list_params(filters),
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

    async def calculate_order(
        self,
        portfolio_id: str,
        request: OrderRequest,
    ) -> CalculationResponse:
        """Calculate a basic order (preview fees, trade amount, buying power).

        Args:
            portfolio_id: The portfolio identifier.
            request: Order parameters to calculate.

        Returns:
            Calculation response with order data and fee breakdown.
        """
        logger.debug("Calculating order for portfolio %s", portfolio_id)
        return await self._http.request(
            _POST,
            _calculate_basic_path(portfolio_id),
            response_model=CalculationResponse,
            json_body=_serialize(request),
        )

    async def calculate_realtime_order(
        self,
        portfolio_id: str,
        request: RealtimeOrderRequest,
    ) -> CalculationRealtimeResponse:
        """Calculate a realtime order.

        Args:
            portfolio_id: The portfolio identifier.
            request: Realtime order parameters to calculate.

        Returns:
            Realtime calculation response with order data and fee breakdown.
        """
        logger.debug("Calculating realtime order for portfolio %s", portfolio_id)
        return await self._http.request(
            _POST,
            _calculate_realtime_path(portfolio_id),
            response_model=CalculationRealtimeResponse,
            json_body=_serialize(request),
        )

    async def get_order(
        self,
        portfolio_id: str,
        order_number: str,
    ) -> OrdersModel:
        """Retrieve a specific order by number.

        Args:
            portfolio_id: The portfolio identifier.
            order_number: The order number to retrieve.

        Returns:
            Orders wrapper (may contain multiple entries for partial executions).
        """
        logger.debug("Getting order %s for portfolio %s", order_number, portfolio_id)
        return await self._http.request(
            _GET,
            _get_order_path(portfolio_id, order_number),
            response_model=OrdersModel,
        )

    async def get_order_for_account(
        self,
        portfolio_id: str,
        order_number: str,
        account_id: str,
    ) -> OrdersModel:
        """Retrieve a specific order by number for a specific account.

        Args:
            portfolio_id: The portfolio identifier.
            order_number: The order number to retrieve.
            account_id: The account identifier (e.g. crypto account).

        Returns:
            Orders wrapper (may contain multiple entries for partial executions).
        """
        _log_account(
            "Getting order %s for portfolio %s, account %s",
            order_number,
            portfolio_id,
            account_id=account_id,
        )
        return await self._http.request(
            _GET,
            _get_order_path(portfolio_id, order_number, account_id),
            response_model=OrdersModel,
        )

    async def get_open_orders(
        self,
        portfolio_id: str,
        filters: OrderListFilters,
    ) -> OrdersModel:
        """List open orders for a portfolio.

        Args:
            portfolio_id: The portfolio identifier.
            filters: Query filters (direction, states, pagination, etc.).

        Returns:
            Paginated orders response.
        """
        logger.debug("Listing open orders for portfolio %s", portfolio_id)
        return await self._list_orders(portfolio_id, _OPEN, filters)

    async def get_executed_orders(
        self,
        portfolio_id: str,
        filters: OrderListFilters,
    ) -> OrdersModel:
        """List executed orders for a portfolio.

        Args:
            portfolio_id: The portfolio identifier.
            filters: Query filters (direction, states, pagination, etc.).

        Returns:
            Paginated orders response.
        """
        logger.debug("Listing executed orders for portfolio %s", portfolio_id)
        return await self._list_orders(portfolio_id, _EXECUTED, filters)

    async def get_open_and_executed_orders(
        self,
        portfolio_id: str,
        filters: OrderListFilters,
    ) -> OrdersModel:
        """List all orders (open and executed) for a portfolio.

        Args:
            portfolio_id: The portfolio identifier.
            filters: Query filters (direction, states, pagination, etc.).

        Returns:
            Paginated orders response.
        """
        logger.debug("Listing all orders for portfolio %s", portfolio_id)
        return await self._list_orders(portfolio_id, _ALL, filters)

    async def get_open_orders_for_account(
        self,
        portfolio_id: str,
        account_id: str,
        filters: OrderListFilters,
    ) -> OrdersModel:
        """List open orders for a specific account.

        Args:
            portfolio_id: The portfolio identifier.
            account_id: The account identifier (e.g. crypto account).
            filters: Query filters (direction, states, pagination, etc.).

        Returns:
            Paginated orders response.
        """
        _log_account(
            "Listing open orders for portfolio %s, account %s",
            portfolio_id,
            account_id=account_id,
        )
        return await self._list_orders(portfolio_id, _OPEN, filters, account_id)

    async def get_executed_orders_for_account(
        self,
        portfolio_id: str,
        account_id: str,
        filters: OrderListFilters,
    ) -> OrdersModel:
        """List executed orders for a specific account.

        Args:
            portfolio_id: The portfolio identifier.
            account_id: The account identifier (e.g. crypto account).
            filters: Query filters (direction, states, pagination, etc.).

        Returns:
            Paginated orders response.
        """
        _log_account(
            "Listing executed orders for portfolio %s, account %s",
            portfolio_id,
            account_id=account_id,
        )
        return await self._list_orders(portfolio_id, _EXECUTED, filters, account_id)

    async def get_open_and_executed_orders_for_account(
        self,
        portfolio_id: str,
        account_id: str,
        filters: OrderListFilters,
    ) -> OrdersModel:
        """List all orders (open and executed) for a specific account.

        Args:
            portfolio_id: The portfolio identifier.
            account_id: The account identifier (e.g. crypto account).
            filters: Query filters (direction, states, pagination, etc.).

        Returns:
            Paginated orders response.
        """
        _log_account(
            "Listing all orders for portfolio %s, account %s",
            portfolio_id,
            account_id=account_id,
        )
        return await self._list_orders(portfolio_id, _ALL, filters, account_id)

    async def create_basic_order(
        self,
        portfolio_id: str,
        order_data: CalculatedOrder,
    ) -> Order:
        """Create a basic order with transparent 2FA token acquisition.

        Args:
            portfolio_id: The portfolio identifier.
            order_data: Calculated order data from a prior calculate call.

        Returns:
            The created order.

        Raises:
            TwoFactorError: When 2FA approval fails or times out.
        """
        logger.debug("Creating basic order for portfolio %s", portfolio_id)
        return await self._http_guard.request(
            _POST,
            _create_basic_path(portfolio_id),
            response_model=Order,
            json_body=_serialize_calculated(order_data),
        )

    async def create_realtime_order(
        self,
        portfolio_id: str,
        order_data: CalculatedRealtimeOrder,
        customer_id: Optional[str] = None,
    ) -> Order:
        """Create a realtime order with transparent 2FA token acquisition.

        Args:
            portfolio_id: The portfolio identifier.
            order_data: Calculated realtime order data from a prior calculate call.
            customer_id: Optional customer identifier.

        Returns:
            The created order.

        Raises:
            TwoFactorError: When 2FA approval fails or times out.
        """
        logger.debug("Creating realtime order for portfolio %s", portfolio_id)
        return await self._http_guard.request(
            _POST,
            _create_realtime_path(portfolio_id),
            response_model=Order,
            json_body=_serialize_calculated_realtime(order_data, customer_id),
        )

    async def cancel_order(
        self,
        portfolio_id: str,
        order_number: str,
    ) -> None:
        """Cancel an order with transparent 2FA token acquisition.

        Args:
            portfolio_id: The portfolio identifier.
            order_number: The order number to cancel.

        Raises:
            TwoFactorError: When 2FA approval fails or times out.
            NotFoundError: When the order does not exist.
        """
        logger.debug("Cancelling order %s for portfolio %s", order_number, portfolio_id)
        path = _get_order_path(portfolio_id, order_number)
        await self._http_guard.request_void(_DELETE, path)

    async def _list_orders(
        self,
        portfolio_id: str,
        segment: str,
        filters: OrderListFilters,
        account_id: Optional[str] = None,
    ) -> OrdersModel:
        return await self._http.request(
            _GET,
            _list_orders_path(portfolio_id, segment, account_id),
            response_model=OrdersModel,
            query_params=build_list_params(filters),
        )
