"""Orders resource — order calculation and placement."""

import re

from smartbroker_plus_api.models.orders import (
    CalculationRealtimeResponse,
    CalculationResponse,
    OrderRequest,
    RealtimeOrderRequest,
)
from smartbroker_plus_api.transport.http_client import AsyncHttpClient, HttpClient

_POST = "POST"
_PATH_SEGMENT_PATTERN = re.compile(r"^[\w\-]+$")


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


def _serialize(request: OrderRequest | RealtimeOrderRequest) -> dict[str, object]:
    return request.model_dump(by_alias=True, exclude_none=True)


class Orders:
    """Sync resource for the Orders API endpoints."""

    def __init__(self, http: HttpClient) -> None:
        self._http = http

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


class AsyncOrders:
    """Async resource for the Orders API endpoints."""

    def __init__(self, http: AsyncHttpClient) -> None:
        self._http = http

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
