"""Shared fakes and request helpers for the ``sbplus orders`` CLI tests."""

from typing import Any

from tests._fake_broker import (
    B2B,
    Route,
)
from tests._wire_shapes import (
    calculation_json,
    order_json,
)

ORDERS = f"{B2B}/portfolios/P1/orders"
CALCULATE = f"{ORDERS}/calculate/basic"


def numbered_order_json(order_id: int, **overrides: object) -> dict[str, object]:
    return order_json(id=order_id, number=f"ORD{order_id:04d}", **overrides)


def orders_page(*items: dict[str, object]) -> dict[str, object]:
    return {"items": list(items), "total": len(items), "size": len(items)}


def calc_response_json(direction: str = "BUY") -> dict[str, object]:
    return calculation_json(
        isin="US0378331005",
        securityIdentifier="US0378331005",
        depotNumber="12345",
        accountNumberForPayment="67890",
        exchange="EDG",
        transactionDirection=direction,
        exanteRequestid="req-001",
        totalFee="0.99",
        settleAmount="52.32",
    )


def validation_problem(detail: str) -> dict[str, object]:
    return {"title": "Bad Request", "status": 400, "detail": detail}


def sent_params(route: Route) -> Any:
    assert route.hits == 1, f"expected one request, got {route.hits}"
    return route.requests[0].url.params
