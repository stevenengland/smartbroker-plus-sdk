"""Sync-pure request helpers for the Orders resource.

All functions are pure: no I/O, no httpx, no side effects.

See ``_portfolios_requests.py`` for the full pattern-setter conventions
(issue #77 / PRD #65).
"""

from dataclasses import dataclass
from datetime import date
from typing import Optional

from smartbroker_plus_sdk._models._common import (
    OrderDirectionFilter,
    OrderState,
    OrderStateScope,
    SortDirection,
)
from smartbroker_plus_sdk._models._orders import (
    CalculatedOrder,
    CalculatedRealtimeOrder,
    OrderRequest,
    RealtimeOrderRequest,
)
from smartbroker_plus_sdk._resources._b2b_base import _B2B_BASE_PATH, _B2B_V2_BASE_PATH
from smartbroker_plus_sdk._resources._request import ResourceRequest
from smartbroker_plus_sdk._resources._validation import (
    validate_pagination,
    validate_path_segment,
)

_PORTFOLIO_ID_LABEL = "portfolio_id"
_POST = "POST"


def calculate_basic_path(portfolio_id: str) -> str:
    """Build the calculate-basic endpoint path."""
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    return f"{_B2B_BASE_PATH}/portfolios/{portfolio_id}/orders/calculate/basic"


def calculate_realtime_path(portfolio_id: str) -> str:
    """Build the calculate-realtime endpoint path."""
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    return f"{_B2B_BASE_PATH}/portfolios/{portfolio_id}/orders/calculate/realtime"


def create_basic_path(portfolio_id: str) -> str:
    """Build the create-basic endpoint path."""
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    return f"{_B2B_BASE_PATH}/portfolios/{portfolio_id}/orders/create/basic"


def create_realtime_path(portfolio_id: str) -> str:
    """Build the create-realtime endpoint path."""
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    return f"{_B2B_BASE_PATH}/portfolios/{portfolio_id}/orders/create/realtime"


def get_order_path(
    portfolio_id: str,
    order_number: str,
    account_number: Optional[str] = None,
) -> str:
    """Build the get-order endpoint path."""
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    validate_path_segment(order_number, "order_number")
    if account_number is not None:
        validate_path_segment(account_number, "account_number")
        return (
            f"{_B2B_BASE_PATH}/portfolios/{portfolio_id}"
            f"/account/{account_number}/orders/{order_number}"
        )
    return f"{_B2B_BASE_PATH}/portfolios/{portfolio_id}/orders/{order_number}"


def list_orders_path(
    portfolio_id: str,
    *,
    scope: OrderStateScope,
    account_number: Optional[str] = None,
    include_partial_executions: bool = False,
) -> str:
    """Build the list-orders endpoint path, routing v1/v2 based on parameters."""
    if include_partial_executions and account_number is not None:
        raise ValueError(
            "include_partial_executions=True is not supported with account_number"
            " (no V2 account-scoped endpoint)"
        )
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    segment = scope.value
    if include_partial_executions:
        return f"{_B2B_V2_BASE_PATH}/portfolios/{portfolio_id}/orders/{segment}"
    if account_number is not None:
        validate_path_segment(account_number, "account_number")
        return (
            f"{_B2B_BASE_PATH}/portfolios/{portfolio_id}"
            f"/account/{account_number}/orders/{segment}"
        )
    return f"{_B2B_BASE_PATH}/portfolios/{portfolio_id}/orders/{segment}"


def serialize_order_request(request: OrderRequest) -> dict[str, object]:
    """Serialize an OrderRequest for use as a JSON body."""
    return request.model_dump(by_alias=True, exclude_none=True)


def serialize_realtime_request(request: RealtimeOrderRequest) -> dict[str, object]:
    """Serialize a RealtimeOrderRequest for use as a JSON body."""
    return request.model_dump(by_alias=True, exclude_none=True)


def serialize_calculated(order_data: CalculatedOrder) -> dict[str, object]:
    """Wrap a CalculatedOrder in the orderData envelope."""
    return {"orderData": order_data.model_dump(by_alias=True, exclude_none=True)}


def serialize_calculated_realtime(
    order_data: CalculatedRealtimeOrder,
    customer_id: Optional[str] = None,
) -> dict[str, object]:
    """Wrap a CalculatedRealtimeOrder in the orderData envelope."""
    body: dict[str, object] = {
        "orderData": order_data.model_dump(by_alias=True, exclude_none=True),
    }
    if customer_id is not None:
        body["customerId"] = customer_id
    return body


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

    def __post_init__(self) -> None:
        validate_pagination(self.page_offset, self.page_size)


def build_list_params(
    filters: OrderListFilters,
) -> dict[str, str | list[str]]:
    """Serialize an OrderListFilters instance into HTTP query parameters."""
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


def build_list_orders_request(
    portfolio_id: str,
    *,
    scope: OrderStateScope,
    filters: OrderListFilters,
    account_number: Optional[str] = None,
    include_partial_executions: bool = False,
) -> ResourceRequest:
    """Describe GET /b2b/api/v1(v2)/portfolios/{id}/(account/{aid}/)?orders/{scope}."""
    return ResourceRequest(
        method="GET",
        path=list_orders_path(
            portfolio_id,
            scope=scope,
            account_number=account_number,
            include_partial_executions=include_partial_executions,
        ),
        query_params=build_list_params(filters),
    )


def build_get_order_request(
    portfolio_id: str,
    order_number: str,
    *,
    account_number: Optional[str] = None,
) -> ResourceRequest:
    """Describe GET /b2b/api/v1/portfolios/{id}/(account/{aid}/)?orders/{num}."""
    return ResourceRequest(
        method="GET",
        path=get_order_path(portfolio_id, order_number, account_number),
    )


def build_calculate_request(
    portfolio_id: str,
    request: OrderRequest,
) -> ResourceRequest:
    """Describe POST /b2b/api/v1/portfolios/{id}/orders/calculate/basic."""
    return ResourceRequest(
        method=_POST,
        path=calculate_basic_path(portfolio_id),
        json_body=serialize_order_request(request),
    )


def build_calculate_realtime_request(
    portfolio_id: str,
    request: RealtimeOrderRequest,
) -> ResourceRequest:
    """Describe POST /b2b/api/v1/portfolios/{id}/orders/calculate/realtime."""
    return ResourceRequest(
        method=_POST,
        path=calculate_realtime_path(portfolio_id),
        json_body=serialize_realtime_request(request),
    )


def build_place_request(
    portfolio_id: str,
    order_data: CalculatedOrder,
) -> ResourceRequest:
    """Describe POST /b2b/api/v1/portfolios/{id}/orders/create/basic."""
    return ResourceRequest(
        method=_POST,
        path=create_basic_path(portfolio_id),
        json_body=serialize_calculated(order_data),
    )


def build_place_realtime_request(
    portfolio_id: str,
    order_data: CalculatedRealtimeOrder,
    customer_id: Optional[str] = None,
) -> ResourceRequest:
    """Describe POST /b2b/api/v1/portfolios/{id}/orders/create/realtime."""
    return ResourceRequest(
        method=_POST,
        path=create_realtime_path(portfolio_id),
        json_body=serialize_calculated_realtime(order_data, customer_id),
    )


def build_cancel_request(
    portfolio_id: str,
    order_number: str,
) -> ResourceRequest:
    """Describe DELETE /b2b/api/v1/portfolios/{id}/orders/{num}."""
    return ResourceRequest(
        method="DELETE",
        path=get_order_path(portfolio_id, order_number),
    )
