"""Smoke tests driving SmartbrokerClient/AsyncSmartbrokerClient from the public surface."""

from collections.abc import Awaitable
from typing import Callable

import pytest

from smartbroker_plus_sdk import (
    OrderDirectionFilter,
    OrderListFilters,
    OrderStateScope,
)
from tests._fake_broker import (
    FakeBroker,
)
from tests._public_client import (
    async_wire_client,
    wire_client,
)
from tests._v1_deprecation import (
    v1_deprecation_muted,
)
from tests._wire_shapes import (
    account_numbers_json,
    order_json,
)

_PORTFOLIO = "P-1"
_ORDER = "ORD-001"
_ACCOUNT = "ACC-001"
_ISIN = "US67066G1040"
_EXANTE = "exante-abc-123"


def _orders_resp() -> dict[str, object]:
    return {"items": [], "size": 0, "total": 0}


def _positions_resp() -> dict[str, object]:
    return {"items": [], "size": 0, "total": 0}


def _profile_resp() -> dict[str, object]:
    return account_numbers_json()


def _account_txns_resp() -> dict[str, object]:
    return {"accountTransactionList": []}


def _mod_props_resp() -> dict[str, object]:
    return {
        "orderData": order_json(number=_ORDER, isin=_ISIN),
        "currentValues": {},
        "capabilities": {},
    }


def _filters() -> OrderListFilters:
    return OrderListFilters(order_direction=OrderDirectionFilter.ALL)


def _answering(http_method: str, url_path: str, body: object) -> FakeBroker:
    broker = FakeBroker()
    broker.on(http_method, url_path, json=body)
    return broker


_FACADE_SCENARIOS = [
    pytest.param(
        lambda c: c.orders.list(
            _PORTFOLIO,
            scope=OrderStateScope.OPEN,
            filters=_filters(),
        ),
        "GET",
        f"/b2b/api/v1/portfolios/{_PORTFOLIO}/orders/open",
        _orders_resp,
        id="orders-list_open",
    ),
    pytest.param(
        lambda c: c.portfolios.get_portfolios(),
        "GET",
        "/b2b/api/v1/portfolios",
        list,
        id="portfolios-get",
    ),
    pytest.param(
        lambda c: c.positions.get_positions(_PORTFOLIO),
        "GET",
        f"/b2b/api/v1/portfolios/{_PORTFOLIO}/positions",
        _positions_resp,
        id="positions-get",
    ),
    pytest.param(
        lambda c: c.tradeability.check_tradeability(_PORTFOLIO, _ISIN),
        "GET",
        f"/b2b/api/v2/portfolios/{_PORTFOLIO}/tradeability/{_ISIN}",
        dict,
        id="tradeability-check",
    ),
    pytest.param(
        lambda c: c.marketstate.get_crypto_prices(_ISIN),
        "GET",
        "/b2b/api/v1/marketstate",
        dict,
        id="marketstate-crypto",
    ),
    pytest.param(
        lambda c: c.cost_report.get_cost_estimation(_PORTFOLIO, _EXANTE),
        "GET",
        f"/b2b/api/v1/portfolios/{_PORTFOLIO}/orders/costreport/{_EXANTE}",
        dict,
        id="cost_report-estimate",
    ),
    pytest.param(
        lambda c: c.account_transactions.get_account_transactions(
            _PORTFOLIO,
            _ACCOUNT,
        ),
        "GET",
        f"/b2b/api/v1/portfolios/{_PORTFOLIO}/accounttransactions/{_ACCOUNT}",
        _account_txns_resp,
        id="account_txns-get",
    ),
    pytest.param(
        lambda c: c.order_modifications.get_modification_properties(
            _PORTFOLIO,
            _ORDER,
        ),
        "GET",
        f"/b2b/api/v1/portfolios/{_PORTFOLIO}/orders/{_ORDER}/modification-properties",
        _mod_props_resp,
        id="mods-props",
    ),
    pytest.param(
        lambda c: c.profile.get_account_numbers(),
        "GET",
        "/b2b/api/v1/profiles/me/account-numbers",
        _profile_resp,
        id="profile-acct_numbers",
    ),
    pytest.param(
        lambda c: c.health.check(),
        "GET",
        "/b2b/api/v1/health",
        dict,
        id="health-check",
    ),
]


@pytest.mark.parametrize("action,http_method,url_path,body_fn", _FACADE_SCENARIOS)
class TestSyncFacadeSmoke:
    """Parametrized sync smoke tests for every public facade resource."""

    def test_dispatches_correct_request(
        self,
        action: Callable[..., object],
        http_method: str,
        url_path: str,
        body_fn: Callable[[], object],
    ) -> None:
        broker = _answering(http_method, url_path, body_fn())
        with v1_deprecation_muted():
            action(wire_client(broker))
        assert [(request.method, request.url.path) for request in broker.requests] == [
            (http_method, url_path)
        ]


@pytest.mark.parametrize("action,http_method,url_path,body_fn", _FACADE_SCENARIOS)
class TestAsyncFacadeSmoke:
    """Parametrized async smoke tests for every public facade resource."""

    @pytest.mark.asyncio
    async def test_dispatches_correct_request(
        self,
        action: Callable[..., object],
        http_method: str,
        url_path: str,
        body_fn: Callable[[], object],
    ) -> None:
        broker = _answering(http_method, url_path, body_fn())
        with v1_deprecation_muted():
            coro_or_result = action(async_wire_client(broker))
            if isinstance(coro_or_result, Awaitable):
                await coro_or_result
        assert [(request.method, request.url.path) for request in broker.requests] == [
            (http_method, url_path)
        ]
