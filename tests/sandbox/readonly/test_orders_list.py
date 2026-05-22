"""Readonly sandbox: order list — open and executed scopes."""

from __future__ import annotations

from smartbroker_plus_sdk import (
    OrderDirectionFilter,
    OrderListFilters,
    Orders,
    OrderStateScope,
    SmartbrokerClient,
)


def test_orders_list_open(
    sandbox_client: SmartbrokerClient, sandbox_portfolio_id: str
) -> None:
    filters = OrderListFilters(order_direction=OrderDirectionFilter.ALL)
    result = sandbox_client.orders.list(
        sandbox_portfolio_id,
        scope=OrderStateScope.OPEN,
        filters=filters,
    )

    assert isinstance(result, Orders)
    assert result.total is not None
    assert result.total >= 0


def test_orders_list_executed(
    sandbox_client: SmartbrokerClient, sandbox_portfolio_id: str
) -> None:
    filters = OrderListFilters(order_direction=OrderDirectionFilter.ALL)
    result = sandbox_client.orders.list(
        sandbox_portfolio_id,
        scope=OrderStateScope.EXECUTED,
        filters=filters,
    )

    assert isinstance(result, Orders)
    assert result.total is not None
    assert result.total >= 0
