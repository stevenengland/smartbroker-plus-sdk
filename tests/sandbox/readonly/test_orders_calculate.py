"""Readonly sandbox: order calculate — basic and realtime endpoints."""

from __future__ import annotations

from smartbroker_plus_sdk import (
    CalculationRealtimeResponse,
    CalculationResponse,
    OrderDirection,
    OrderModel,
    OrderRequest,
    RealtimeOrderRequest,
    SmartbrokerClient,
    ValidityType,
)


def test_calculate_basic_market_buy(
    sandbox_client: SmartbrokerClient, sandbox_portfolio_id: str
) -> None:
    result = sandbox_client.orders.calculate(
        sandbox_portfolio_id,
        OrderRequest(
            direction=OrderDirection.BUY,
            isin="DE0007100000",
            exchange="GETTEX",
            model=OrderModel.MARKET,
            units=1.0,
            validity_type=ValidityType.GOOD_FOR_THE_DAY,
        ),
    )

    assert isinstance(result, CalculationResponse)
    assert result.order_data is not None
    assert result.fees is not None


def test_calculate_realtime_buy(
    sandbox_client: SmartbrokerClient,
    sandbox_portfolio_id: str,
    require_open_venue: None,
) -> None:
    """A realtime quote needs a trading venue; the basic calculation does not.

    ``test_calculate_basic_market_buy`` above deliberately carries no
    such guard — it is what keeps answering while the exchange is shut,
    and is the endpoint the venue probe itself reads.
    """
    result = sandbox_client.orders.calculate_realtime(
        sandbox_portfolio_id,
        RealtimeOrderRequest(
            direction=OrderDirection.BUY,
            isin="DE0007100000",
            exchange="GETTEX",
            units=1.0,
        ),
    )

    assert isinstance(result, CalculationRealtimeResponse)
    assert result.order_data is not None
    assert result.fees is not None
