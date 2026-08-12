"""Readonly sandbox: cost estimation — calculate order then fetch cost report."""

from __future__ import annotations

import os

import pytest

from smartbroker_plus_sdk import (
    CostReport,
    OrderDirection,
    OrderModel,
    OrderRequest,
    SmartbrokerClient,
    ValidityType,
)


def test_cost_report_calculate(
    sandbox_client: SmartbrokerClient, sandbox_portfolio_id: str
) -> None:
    isin = os.environ.get("SB_SANDBOX_ISIN", "")
    exchange = os.environ.get("SB_SANDBOX_EXCHANGE", "")
    if not isin or not exchange:
        pytest.skip("SB_SANDBOX_ISIN or SB_SANDBOX_EXCHANGE not set")

    calculation = sandbox_client.orders.calculate(
        sandbox_portfolio_id,
        OrderRequest(
            direction=OrderDirection.BUY,
            isin=isin,
            exchange=exchange,
            model=OrderModel.MARKET,
            units=1.0,
            validity_type=ValidityType.GOOD_FOR_THE_DAY,
        ),
    )
    exante_request_id = calculation.order_data.exante_request_id

    result = sandbox_client.cost_report.get_cost_estimation(
        sandbox_portfolio_id, exante_request_id
    )

    assert isinstance(result, CostReport)
    assert result.order_data is not None
