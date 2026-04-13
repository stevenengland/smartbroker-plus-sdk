"""Orders resource — order calculation, placement, and listing."""

import logging
from collections.abc import Awaitable
from dataclasses import dataclass
from datetime import date
from typing import Callable, Optional, Union

from smartbroker_plus_api.auth.two_factor import AsyncTwoFactorClient, TwoFactorClient
from smartbroker_plus_api.models.common import (
    ApiVersion,
    OrderDirectionFilter,
    OrderState,
    SortDirection,
)
from smartbroker_plus_api.models.orders import (
    CalculatedOrder,
    CalculationRealtimeResponse,
    CalculationResponse,
    Order,
    OrderRequest,
    Orders as OrdersModel,
    RealtimeOrderRequest,
)
from smartbroker_plus_api.resources._validation import validate_path_segment
from smartbroker_plus_api.transport.http_client import AsyncHttpClient, HttpClient

logger = logging.getLogger(__name__)

_GET = "GET"
_POST = "POST"
_DELETE = "DELETE"
_TWO_FA_HEADER = "X-2FA-TOKEN"
_PORTFOLIO_ID_LABEL = "portfolio_id"
_TWO_FA_REQUIRED_MSG = "2FA client and bearer token source are required"


def _calculate_basic_path(portfolio_id: str) -> str:
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    return f"/v1/portfolios/{portfolio_id}/orders/calculate/basic"


def _calculate_realtime_path(portfolio_id: str) -> str:
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    return f"/v1/portfolios/{portfolio_id}/orders/calculate/realtime"


def _create_basic_path(portfolio_id: str) -> str:
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    return f"/v1/portfolios/{portfolio_id}/orders/create/basic"


def _serialize(request: OrderRequest | RealtimeOrderRequest) -> dict[str, object]:
    return request.model_dump(by_alias=True, exclude_none=True)


def _serialize_calculated(order_data: CalculatedOrder) -> dict[str, object]:
    return {"orderData": order_data.model_dump(by_alias=True, exclude_none=True)}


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
    version: ApiVersion,
    account_id: Optional[str] = None,
) -> str:
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    if account_id is not None:
        validate_path_segment(account_id, "account_id")
        return (
            f"/v1/portfolios/{portfolio_id}" f"/account/{account_id}/orders/{segment}"
        )
    return f"/{version.value}/portfolios/{portfolio_id}/orders/{segment}"


def _resolve_version(
    per_call: Optional[ApiVersion],
    resource_default: ApiVersion,
    account_id: Optional[str],
) -> ApiVersion:
    if account_id is not None:
        return ApiVersion.V1
    if per_call is not None:
        return per_call
    return resource_default


@dataclass(frozen=True)
class OrderListFilters:
    """Query parameters for order list endpoints."""

    order_direction: OrderDirectionFilter
    order_states: Optional[list[OrderState]] = None
    number: Optional[str] = None
    isin: Optional[str] = None
    exchange: Optional[str] = None
    from_date: Optional[date] = None
    to_date: Optional[date] = None
    page_offset: Optional[int] = None
    page_size: Optional[int] = None
    sort_direction: Optional[SortDirection] = None
    sort_columns: Optional[list[str]] = None


def _build_list_params(
    filters: OrderListFilters,
) -> dict[str, str | list[str]]:
    query: dict[str, str | list[str]] = {
        "orderDirection": filters.order_direction.value,
    }
    if filters.order_states is not None:
        query["orderStates"] = [state.value for state in filters.order_states]
    if filters.number is not None:
        query["number"] = filters.number
    if filters.isin is not None:
        query["isin"] = filters.isin
    if filters.exchange is not None:
        query["exchange"] = filters.exchange
    if filters.from_date is not None:
        query["from"] = filters.from_date.isoformat()
    if filters.to_date is not None:
        query["to"] = filters.to_date.isoformat()
    if filters.page_offset is not None:
        query["pageOffset"] = str(filters.page_offset)
    if filters.page_size is not None:
        query["pageSize"] = str(filters.page_size)
    if filters.sort_direction is not None:
        query["sortDirection"] = filters.sort_direction.value
    if filters.sort_columns is not None:
        query["sortColumns"] = filters.sort_columns
    return query


class Orders:
    """Sync resource for the Orders API endpoints."""

    def __init__(
        self,
        http: HttpClient,
        two_factor: Optional[TwoFactorClient] = None,
        bearer_token_source: Optional[Callable[[], str]] = None,
        api_version: ApiVersion = ApiVersion.V2,
    ) -> None:
        self._http = http
        self._two_factor = two_factor
        self._bearer_token_source = bearer_token_source
        self._api_version = api_version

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
        account_id: Optional[str] = None,
    ) -> OrdersModel:
        """Retrieve a specific order by number.

        Args:
            portfolio_id: The portfolio identifier.
            order_number: The order number to retrieve.
            account_id: Optional account ID to scope the request.

        Returns:
            Orders wrapper (may contain multiple entries for partial executions).
        """
        logger.debug("Getting order %s for portfolio %s", order_number, portfolio_id)
        return self._http.request(
            _GET,
            _get_order_path(portfolio_id, order_number, account_id),
            response_model=OrdersModel,
        )

    def get_open_orders(
        self,
        portfolio_id: str,
        filters: OrderListFilters,
        account_id: Optional[str] = None,
        api_version: Optional[ApiVersion] = None,
    ) -> OrdersModel:
        """List open orders for a portfolio.

        Args:
            portfolio_id: The portfolio identifier.
            filters: Query filters (direction, states, pagination, etc.).
            account_id: Optional account ID (forces V1).
            api_version: Override the resource-level API version.

        Returns:
            Paginated orders response.
        """
        logger.debug("Listing open orders for portfolio %s", portfolio_id)
        version = _resolve_version(api_version, self._api_version, account_id)
        return self._http.request(
            _GET,
            _list_orders_path(portfolio_id, "open", version, account_id),
            response_model=OrdersModel,
            query_params=_build_list_params(filters),
        )

    def get_executed_orders(
        self,
        portfolio_id: str,
        filters: OrderListFilters,
        account_id: Optional[str] = None,
        api_version: Optional[ApiVersion] = None,
    ) -> OrdersModel:
        """List executed orders for a portfolio.

        Args:
            portfolio_id: The portfolio identifier.
            filters: Query filters (direction, states, pagination, etc.).
            account_id: Optional account ID (forces V1).
            api_version: Override the resource-level API version.

        Returns:
            Paginated orders response.
        """
        logger.debug("Listing executed orders for portfolio %s", portfolio_id)
        version = _resolve_version(api_version, self._api_version, account_id)
        return self._http.request(
            _GET,
            _list_orders_path(portfolio_id, "executed", version, account_id),
            response_model=OrdersModel,
            query_params=_build_list_params(filters),
        )

    def get_open_and_executed_orders(
        self,
        portfolio_id: str,
        filters: OrderListFilters,
        account_id: Optional[str] = None,
        api_version: Optional[ApiVersion] = None,
    ) -> OrdersModel:
        """List all orders (open and executed) for a portfolio.

        Args:
            portfolio_id: The portfolio identifier.
            filters: Query filters (direction, states, pagination, etc.).
            account_id: Optional account ID (forces V1).
            api_version: Override the resource-level API version.

        Returns:
            Paginated orders response.
        """
        logger.debug("Listing all orders for portfolio %s", portfolio_id)
        version = _resolve_version(api_version, self._api_version, account_id)
        return self._http.request(
            _GET,
            _list_orders_path(portfolio_id, "all", version, account_id),
            response_model=OrdersModel,
            query_params=_build_list_params(filters),
        )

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
            RuntimeError: When 2FA client or bearer token source is not configured.
        """
        logger.debug("Creating basic order for portfolio %s", portfolio_id)
        token_id = self._require_two_fa_token()
        return self._http.request(
            _POST,
            _create_basic_path(portfolio_id),
            response_model=Order,
            json_body=_serialize_calculated(order_data),
            headers={_TWO_FA_HEADER: token_id},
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
            RuntimeError: When 2FA client or bearer token source is not configured.
        """
        logger.debug("Cancelling order %s for portfolio %s", order_number, portfolio_id)
        token_id = self._require_two_fa_token()
        self._http.request_void(
            _DELETE,
            _get_order_path(portfolio_id, order_number),
            headers={_TWO_FA_HEADER: token_id},
        )

    def _require_two_fa_token(self) -> str:
        if self._two_factor is None or self._bearer_token_source is None:
            raise RuntimeError(_TWO_FA_REQUIRED_MSG)
        return self._two_factor.acquire_approved_token(
            self._bearer_token_source(),
        )


_AsyncTokenSource = Callable[[], Union[str, Awaitable[str]]]


class AsyncOrders:
    """Async resource for the Orders API endpoints."""

    def __init__(
        self,
        http: AsyncHttpClient,
        two_factor: Optional[AsyncTwoFactorClient] = None,
        bearer_token_source: Optional[_AsyncTokenSource] = None,
        api_version: ApiVersion = ApiVersion.V2,
    ) -> None:
        self._http = http
        self._two_factor = two_factor
        self._bearer_token_source = bearer_token_source
        self._api_version = api_version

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
        account_id: Optional[str] = None,
    ) -> OrdersModel:
        """Retrieve a specific order by number.

        Args:
            portfolio_id: The portfolio identifier.
            order_number: The order number to retrieve.
            account_id: Optional account ID to scope the request.

        Returns:
            Orders wrapper (may contain multiple entries for partial executions).
        """
        logger.debug("Getting order %s for portfolio %s", order_number, portfolio_id)
        return await self._http.request(
            _GET,
            _get_order_path(portfolio_id, order_number, account_id),
            response_model=OrdersModel,
        )

    async def get_open_orders(
        self,
        portfolio_id: str,
        filters: OrderListFilters,
        account_id: Optional[str] = None,
        api_version: Optional[ApiVersion] = None,
    ) -> OrdersModel:
        """List open orders for a portfolio.

        Args:
            portfolio_id: The portfolio identifier.
            filters: Query filters (direction, states, pagination, etc.).
            account_id: Optional account ID (forces V1).
            api_version: Override the resource-level API version.

        Returns:
            Paginated orders response.
        """
        logger.debug("Listing open orders for portfolio %s", portfolio_id)
        version = _resolve_version(api_version, self._api_version, account_id)
        return await self._http.request(
            _GET,
            _list_orders_path(portfolio_id, "open", version, account_id),
            response_model=OrdersModel,
            query_params=_build_list_params(filters),
        )

    async def get_executed_orders(
        self,
        portfolio_id: str,
        filters: OrderListFilters,
        account_id: Optional[str] = None,
        api_version: Optional[ApiVersion] = None,
    ) -> OrdersModel:
        """List executed orders for a portfolio.

        Args:
            portfolio_id: The portfolio identifier.
            filters: Query filters (direction, states, pagination, etc.).
            account_id: Optional account ID (forces V1).
            api_version: Override the resource-level API version.

        Returns:
            Paginated orders response.
        """
        logger.debug("Listing executed orders for portfolio %s", portfolio_id)
        version = _resolve_version(api_version, self._api_version, account_id)
        return await self._http.request(
            _GET,
            _list_orders_path(portfolio_id, "executed", version, account_id),
            response_model=OrdersModel,
            query_params=_build_list_params(filters),
        )

    async def get_open_and_executed_orders(
        self,
        portfolio_id: str,
        filters: OrderListFilters,
        account_id: Optional[str] = None,
        api_version: Optional[ApiVersion] = None,
    ) -> OrdersModel:
        """List all orders (open and executed) for a portfolio.

        Args:
            portfolio_id: The portfolio identifier.
            filters: Query filters (direction, states, pagination, etc.).
            account_id: Optional account ID (forces V1).
            api_version: Override the resource-level API version.

        Returns:
            Paginated orders response.
        """
        logger.debug("Listing all orders for portfolio %s", portfolio_id)
        version = _resolve_version(api_version, self._api_version, account_id)
        return await self._http.request(
            _GET,
            _list_orders_path(portfolio_id, "all", version, account_id),
            response_model=OrdersModel,
            query_params=_build_list_params(filters),
        )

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
            RuntimeError: When 2FA client or bearer token source is not configured.
        """
        logger.debug("Creating basic order for portfolio %s", portfolio_id)
        token_id = await self._require_two_fa_token()
        return await self._http.request(
            _POST,
            _create_basic_path(portfolio_id),
            response_model=Order,
            json_body=_serialize_calculated(order_data),
            headers={_TWO_FA_HEADER: token_id},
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
            RuntimeError: When 2FA client or bearer token source is not configured.
        """
        logger.debug("Cancelling order %s for portfolio %s", order_number, portfolio_id)
        token_id = await self._require_two_fa_token()
        await self._http.request_void(
            _DELETE,
            _get_order_path(portfolio_id, order_number),
            headers={_TWO_FA_HEADER: token_id},
        )

    async def _require_two_fa_token(self) -> str:
        if self._two_factor is None or self._bearer_token_source is None:
            raise RuntimeError(_TWO_FA_REQUIRED_MSG)
        bearer = self._bearer_token_source()
        if not isinstance(bearer, str):
            bearer = await bearer
        return await self._two_factor.acquire_approved_token(bearer)
