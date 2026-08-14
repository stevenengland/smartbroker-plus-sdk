"""Smoke tests driving SmartbrokerClient/AsyncSmartbrokerClient from the public surface."""

from collections.abc import Awaitable
from typing import Callable, cast

import httpx
import pytest
from mockito import arg_that, mock, verify, when

from smartbroker_plus_sdk import (
    AsyncSmartbrokerClient,
    OrderDirectionFilter,
    OrderListFilters,
    OrderStateScope,
    SmartbrokerClient,
)
from tests._v1_deprecation import (  # private-import-allow: test-suite-internal helper
    v1_deprecation_muted,
)

_BASE_URL = "https://api.example.com"
_TOKEN_URL = "https://auth.example.com/realms/test/protocol/openid-connect/token"
_CLIENT_ID = "cid"
_CLIENT_SECRET = "secret"
_PORTFOLIO = "P-1"
_ORDER = "ORD-001"
_ACCOUNT = "ACC-001"
_ISIN = "US67066G1040"
_EXANTE = "exante-abc-123"


def _token_json() -> dict[str, object]:
    return {
        "access_token": "tok",
        "refresh_token": "ref",
        "expires_in": 300,
        "token_type": "Bearer",
    }


def _api_resp(body: object) -> httpx.Response:
    return httpx.Response(200, json=body, request=httpx.Request("GET", _BASE_URL))


def _order_json() -> dict[str, object]:
    return {
        "id": 1,
        "number": _ORDER,
        "isin": _ISIN,
        "assetName": "Test AG",
        "assetQuotation": "UNIT",
        "instrumentType": "SHARE",
        "direction": "BUY",
        "exchange": "NAD",
        "units": 1.0,
        "model": "MARKET",
        "status": "OPEN",
        "validityType": "GOOD_FOR_THE_DAY",
        "isCancellable": True,
        "isModifiable": True,
        "creationDateTime": "2024-01-15T10:00:00Z",
        "tradeCurrency": "EUR",
    }


def _orders_resp() -> dict[str, object]:
    return {"items": [], "size": 0, "total": 0}


def _positions_resp() -> dict[str, object]:
    return {"items": [], "size": 0, "total": 0}


def _profile_resp() -> dict[str, object]:
    return {
        "accountNumber": "ACC-001",
        "custodyAccountNumber": "CUS-001",
        "customerNumber": "CN-001",
    }


def _account_txns_resp() -> dict[str, object]:
    return {"accountTransactionList": []}


def _mod_props_resp() -> dict[str, object]:
    return {"orderData": _order_json(), "currentValues": {}, "capabilities": {}}


def _filters() -> OrderListFilters:
    return OrderListFilters(order_direction=OrderDirectionFilter.ALL)


def _make_sync(raw: httpx.Client, body: object) -> SmartbrokerClient:
    when(raw).post(...).thenReturn(httpx.Response(200, json=_token_json()))
    when(raw).request(...).thenReturn(_api_resp(body))
    client = SmartbrokerClient(
        base_url=_BASE_URL,
        token_url=_TOKEN_URL,
        api_key=None,
        client_id=_CLIENT_ID,
        client_secret=_CLIENT_SECRET,
        httpx_client=raw,
    )
    client.exchange_authorization_code("code", "https://r.co", "v")
    return client


async def _make_async(raw: httpx.AsyncClient, body: object) -> AsyncSmartbrokerClient:
    when(raw).post(...).thenReturn(httpx.Response(200, json=_token_json()))
    when(raw).request(...).thenReturn(_api_resp(body))
    client = AsyncSmartbrokerClient(
        base_url=_BASE_URL,
        token_url=_TOKEN_URL,
        api_key=None,
        client_id=_CLIENT_ID,
        client_secret=_CLIENT_SECRET,
        httpx_client=raw,
    )
    await client.exchange_authorization_code("code", "https://r.co", "v")
    return client


def _url_matches(expected: str) -> Callable[[object], bool]:
    """Return a predicate that matches URLs ending with *expected*."""

    def _check(actual: object) -> bool:
        return str(actual).endswith(expected)

    return _check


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
        lambda c: c.transactions.list_pending(),
        "GET",
        "/transaction-service/api/v1/transactions/me",
        list,
        id="txns-list_pending",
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
        raw = cast(httpx.Client, mock(httpx.Client))
        client = _make_sync(raw, body_fn())
        with v1_deprecation_muted():
            action(client)
        verify(raw).request(
            http_method,
            arg_that(_url_matches(url_path)),
            ...,
        )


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
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        client = await _make_async(raw, body_fn())
        with v1_deprecation_muted():
            coro_or_result = action(client)
            if isinstance(coro_or_result, Awaitable):
                await coro_or_result
        verify(raw).request(
            http_method,
            arg_that(_url_matches(url_path)),
            ...,
        )
