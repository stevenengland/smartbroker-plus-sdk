"""Orders resource — order calculation and placement."""

import re
from collections.abc import Awaitable
from typing import Callable, Optional, Union

from smartbroker_plus_api.auth.two_factor import AsyncTwoFactorClient, TwoFactorClient
from smartbroker_plus_api.models.orders import (
    CalculatedOrder,
    CalculationRealtimeResponse,
    CalculationResponse,
    Order,
    OrderRequest,
    RealtimeOrderRequest,
)
from smartbroker_plus_api.transport.http_client import AsyncHttpClient, HttpClient

_POST = "POST"
_PATH_SEGMENT_PATTERN = re.compile(r"^[\w\-]+$")
_TWO_FA_HEADER = "X-2FA-TOKEN"


def _validate_path_segment(segment: str, label: str) -> str:
    if not _PATH_SEGMENT_PATTERN.match(segment):
        raise ValueError(
            f"{label} contains invalid characters: {segment!r}",
        )
    return segment


def _calculate_basic_path(portfolio_id: str) -> str:
    _validate_path_segment(portfolio_id, "portfolio_id")
    return f"/v1/portfolios/{portfolio_id}/orders/calculate/basic"


def _calculate_realtime_path(portfolio_id: str) -> str:
    _validate_path_segment(portfolio_id, "portfolio_id")
    return f"/v1/portfolios/{portfolio_id}/orders/calculate/realtime"


def _create_basic_path(portfolio_id: str) -> str:
    _validate_path_segment(portfolio_id, "portfolio_id")
    return f"/v1/portfolios/{portfolio_id}/orders/create/basic"


def _serialize(request: OrderRequest | RealtimeOrderRequest) -> dict[str, object]:
    return request.model_dump(by_alias=True, exclude_none=True)


def _serialize_calculated(order_data: CalculatedOrder) -> dict[str, object]:
    return {"orderData": order_data.model_dump(by_alias=True, exclude_none=True)}


class Orders:
    """Sync resource for the Orders API endpoints."""

    def __init__(
        self,
        http: HttpClient,
        two_factor: Optional[TwoFactorClient] = None,
        bearer_token_source: Optional[Callable[[], str]] = None,
    ) -> None:
        self._http = http
        self._two_factor = two_factor
        self._bearer_token_source = bearer_token_source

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
        return self._http.request(
            _POST,
            _calculate_realtime_path(portfolio_id),
            response_model=CalculationRealtimeResponse,
            json_body=_serialize(request),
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
        if self._two_factor is None or self._bearer_token_source is None:
            raise RuntimeError("2FA client and bearer token source are required")
        token_id = self._two_factor.acquire_approved_token(
            self._bearer_token_source(),
        )
        return self._http.request(
            _POST,
            _create_basic_path(portfolio_id),
            response_model=Order,
            json_body=_serialize_calculated(order_data),
            headers={_TWO_FA_HEADER: token_id},
        )


_AsyncTokenSource = Callable[[], Union[str, Awaitable[str]]]


class AsyncOrders:
    """Async resource for the Orders API endpoints."""

    def __init__(
        self,
        http: AsyncHttpClient,
        two_factor: Optional[AsyncTwoFactorClient] = None,
        bearer_token_source: Optional[_AsyncTokenSource] = None,
    ) -> None:
        self._http = http
        self._two_factor = two_factor
        self._bearer_token_source = bearer_token_source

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
        return await self._http.request(
            _POST,
            _calculate_realtime_path(portfolio_id),
            response_model=CalculationRealtimeResponse,
            json_body=_serialize(request),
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
        if self._two_factor is None or self._bearer_token_source is None:
            raise RuntimeError("2FA client and bearer token source are required")
        bearer = self._bearer_token_source()
        if not isinstance(bearer, str):
            bearer = await bearer
        token_id = await self._two_factor.acquire_approved_token(bearer)
        return await self._http.request(
            _POST,
            _create_basic_path(portfolio_id),
            response_model=Order,
            json_body=_serialize_calculated(order_data),
            headers={_TWO_FA_HEADER: token_id},
        )
