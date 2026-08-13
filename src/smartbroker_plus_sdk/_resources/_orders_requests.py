"""Sync-pure request helpers for the Orders resource.

All functions are pure over inputs apart from a debug log: no I/O, no httpx, no await.

See ``_portfolios_requests.py`` for the full pattern-setter conventions
(issue #77 / PRD #65).
"""

import logging
from dataclasses import dataclass, field, replace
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
from smartbroker_plus_sdk._models._paging import Paging
from smartbroker_plus_sdk._resources._b2b_base import _B2B_BASE_PATH, _B2B_V2_BASE_PATH
from smartbroker_plus_sdk._resources._request import ResourceRequest
from smartbroker_plus_sdk._resources._validation import validate_path_segment

logger = logging.getLogger(__name__)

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


def get_order_by_internal_id_path(portfolio_id: str, internal_id: int) -> str:
    """Build the get-order-by-internal-id endpoint path.

    ``internal_id`` is the vendor's 64-bit ``Order.id``, distinct from the
    order ``number`` the by-number lookup takes. Typing it as ``int`` is the
    only constraint the SDK imposes: the vendor declares no range of its own.
    """
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    return f"{_B2B_BASE_PATH}/portfolios/{portfolio_id}/orders/byid/{internal_id}"


def list_orders_path(
    portfolio_id: str,
    *,
    scope: OrderStateScope,
    account_number: Optional[str] = None,
    include_partial_executions: bool = False,
) -> str:
    """Build the list-orders endpoint path, routing v1/v2 based on parameters."""
    validate_path_segment(portfolio_id, _PORTFOLIO_ID_LABEL)
    segment = scope.value
    if include_partial_executions:
        if account_number is not None:
            validate_path_segment(account_number, "account_number")
            return (
                f"{_B2B_V2_BASE_PATH}/portfolios/{portfolio_id}"
                f"/account/{account_number}/orders/{segment}"
            )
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
    paging: Paging = field(default_factory=Paging)
    sort_direction: Optional[SortDirection] = None
    sort_columns: Optional[list[str]] = None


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
    query.update(filters.paging.to_query_params())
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


def build_get_order_by_internal_id_request(
    portfolio_id: str,
    internal_id: int,
) -> ResourceRequest:
    """Describe GET /b2b/api/v1/portfolios/{id}/orders/byid/{internalId}."""
    return ResourceRequest(
        method="GET",
        path=get_order_by_internal_id_path(portfolio_id, internal_id),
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


def prepare_list(
    portfolio_id: str,
    *,
    scope: OrderStateScope,
    filters: OrderListFilters,
    account_number: Optional[str] = None,
    include_partial_executions: bool = False,
) -> tuple[ResourceRequest, type[OrdersModel] | type[OrdersV2Model]]:
    """Build the list request and select the v1/v2 response model.

    ``OrdersV2`` is returned when partial-execution summaries are requested,
    ``Orders`` otherwise.
    """
    logger.debug("Listing orders for portfolio %s", portfolio_id)
    request = build_list_orders_request(
        portfolio_id,
        scope=scope,
        filters=filters,
        account_number=account_number,
        include_partial_executions=include_partial_executions,
    )
    model: type[OrdersModel] | type[OrdersV2Model] = (
        OrdersV2Model if include_partial_executions else OrdersModel
    )
    return request, model


def prepare_get(
    portfolio_id: str,
    order_number: str,
    *,
    account_number: Optional[str] = None,
) -> tuple[ResourceRequest, type[OrdersModel]]:
    """Build the get-order request and its response model."""
    logger.debug("Getting order %s in portfolio %s", order_number, portfolio_id)
    request = build_get_order_request(
        portfolio_id, order_number, account_number=account_number
    )
    return request, OrdersModel


def prepare_get_by_internal_id(
    portfolio_id: str,
    internal_id: int,
) -> tuple[ResourceRequest, type[Order]]:
    """Build the get-order-by-internal-id request and its response model.

    The endpoint answers with a bare ``Order``, not the ``Orders`` wrapper
    the by-number lookup returns.
    """
    logger.debug(
        "Getting order by internal id %s in portfolio %s", internal_id, portfolio_id
    )
    return build_get_order_by_internal_id_request(portfolio_id, internal_id), Order


def prepare_calculate(
    portfolio_id: str,
    request: OrderRequest,
) -> tuple[ResourceRequest, type[CalculationResponse]]:
    """Build the calculate request and its response model."""
    logger.debug("Calculating order for portfolio %s", portfolio_id)
    return build_calculate_request(portfolio_id, request), CalculationResponse


def prepare_calculate_realtime(
    portfolio_id: str,
    request: RealtimeOrderRequest,
) -> tuple[ResourceRequest, type[CalculationRealtimeResponse]]:
    """Build the calculate-realtime request and its response model."""
    logger.debug("Calculating realtime order for portfolio %s", portfolio_id)
    return (
        build_calculate_realtime_request(portfolio_id, request),
        CalculationRealtimeResponse,
    )


def prepare_place(
    portfolio_id: str,
    order_data: CalculatedOrder,
) -> tuple[ResourceRequest, type[Order]]:
    """Build the place request and its response model."""
    logger.debug("Placing order for portfolio %s", portfolio_id)
    return build_place_request(portfolio_id, order_data), Order


def prepare_place_realtime(
    portfolio_id: str,
    order_data: CalculatedRealtimeOrder,
    customer_id: Optional[str] = None,
) -> tuple[ResourceRequest, type[Order]]:
    """Build the place-realtime request and its response model."""
    logger.debug("Placing realtime order for portfolio %s", portfolio_id)
    return (
        build_place_realtime_request(portfolio_id, order_data, customer_id),
        Order,
    )


def prepare_cancel(
    portfolio_id: str,
    order_number: str,
) -> tuple[ResourceRequest, None]:
    """Build the cancel request (void DELETE — no response model).

    The model slot is ``None``, matching the void-endpoint convention
    used by ``health.check`` and codified in the ADR.
    """
    logger.debug("Cancelling order %s in portfolio %s", order_number, portfolio_id)
    return build_cancel_request(portfolio_id, order_number), None


def check_iter_all_paging(filters: OrderListFilters) -> None:
    """Reject caller-preset paging — ``iter_all`` manages pagination itself.

    Raises:
        ValueError: When ``filters.paging`` differs from the default ``Paging()``.
    """
    if filters.paging != Paging():
        raise ValueError(
            "iter_all manages pagination; filters.paging must be the default Paging()",
        )


def iter_all_page_filters(
    filters: OrderListFilters,
    *,
    page_ordinal: int,
    page_size: int,
) -> OrderListFilters:
    """Compute the per-page filters for the ``page_ordinal``-th ``iter_all`` page.

    ``page_ordinal`` counts pages from 1; the vendor's ``pageOffset`` counts
    rows. :meth:`Paging.for_page` owns that conversion.
    """
    return replace(filters, paging=Paging.for_page(page_ordinal, page_size))
