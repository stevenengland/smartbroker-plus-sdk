"""Shared filter types and parameter builders for order list endpoints."""

from dataclasses import dataclass
from datetime import date
from typing import Optional

from smartbroker_plus_api._models._common import (
    OrderDirectionFilter,
    OrderState,
    SortDirection,
)
from smartbroker_plus_api._resources._validation import validate_pagination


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
    """Serialize an OrderListFilters instance into HTTP query parameters.

    Args:
        filters: The filter dataclass to serialize.

    Returns:
        A dict suitable for passing as query_params to an HTTP client request.
    """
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
