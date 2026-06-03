"""Readonly sandbox: V2 portfolio-scoped order list (partial-execution summaries).

The V2 list (``include_partial_executions=True``, no account scope) routes
to ``GET /b2b/api/v2/portfolios/{id}/orders/{scope}`` and carries
``partialExecutionSummaries`` as a separate field. This probe is the
ongoing drift signal for that surface; the committed fixture is guarded
network-free in ``tests/models/test_orders.py`` (``TestOrdersV2FromCorpus``).

There is no ``sbplus`` CLI surface for the V2/partial-executions path
(``orders list`` exposes no such flag), so no CLI-parity test exists —
see the corpus README "CLI parity" note.
"""

from __future__ import annotations

from smartbroker_plus_sdk import (
    OrderDirectionFilter,
    OrderListFilters,
    Orders,
    OrderStateScope,
    SmartbrokerClient,
)


def test_orders_v2_list_executed_decodes_to_orders(
    sandbox_client: SmartbrokerClient, sandbox_portfolio_id: str
) -> None:
    filters = OrderListFilters(order_direction=OrderDirectionFilter.ALL)

    result = sandbox_client.orders.list(
        sandbox_portfolio_id,
        scope=OrderStateScope.EXECUTED,
        filters=filters,
        include_partial_executions=True,
    )

    assert isinstance(result, Orders)
    assert result.total is not None
    assert result.total >= 0
    # The V2 structure surfaces partialExecutionSummaries as a separate
    # field — present, though empty until a partial fill is provoked.
    assert result.partial_execution_summaries is None or isinstance(
        result.partial_execution_summaries, dict
    )


def test_orders_v2_list_open_decodes_to_orders(
    sandbox_client: SmartbrokerClient, sandbox_portfolio_id: str
) -> None:
    filters = OrderListFilters(order_direction=OrderDirectionFilter.ALL)

    result = sandbox_client.orders.list(
        sandbox_portfolio_id,
        scope=OrderStateScope.OPEN,
        filters=filters,
        include_partial_executions=True,
    )

    assert isinstance(result, Orders)
    assert result.total is not None
    assert result.total >= 0
