"""Tests for the V2 Orders resource."""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

import inspect
from datetime import date
from typing import Any, cast

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_api import (
    Order,
    OrderDirectionFilter,
    OrderListFilters,
    OrderState,
    Orders,
    SortDirection,
)
from smartbroker_plus_api._resources._orders_v2 import AsyncOrdersV2, OrdersV2
from smartbroker_plus_api._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)
from smartbroker_plus_api._transport._auth_policy import (
    ApiKeyBearerPolicy,
    AsyncApiKeyBearerPolicy,
)
from tests.transport.conftest import async_future

_API_KEY = "key"
_BEARER = "tok"
_PORTFOLIO = "P-1"

_LIST_SEGMENTS = (
    pytest.param("open", "get_open_orders", id="open"),
    pytest.param("executed", "get_executed_orders", id="executed"),
    pytest.param("all", "get_open_and_executed_orders", id="all"),
)


def _order_json() -> dict[str, object]:
    return {
        "id": 12345,
        "number": "ORD-001",
        "isin": "US67066G1040",
        "assetName": "NVIDIA Corp",
        "assetQuotation": "UNIT",
        "instrumentType": "SHARE",
        "direction": "BUY",
        "exchange": "NAD",
        "units": 10.0,
        "model": "MARKET",
        "status": "OPEN",
        "validityType": "GOOD_FOR_THE_DAY",
        "isCancellable": True,
        "isModifiable": True,
        "creationDateTime": "2026-04-04T10:00:00Z",
        "tradeCurrency": "EUR",
    }


def _orders_json() -> dict[str, object]:
    return {"items": [_order_json()], "size": 1, "total": 1}


def _orders_with_summaries_json() -> dict[str, object]:
    return {
        "items": [_order_json()],
        "partialExecutionSummaries": {"ORD-001": _order_json()},
        "size": 1,
        "total": 1,
    }


def _make_response(json_body: object) -> httpx.Response:
    return httpx.Response(
        200,
        json=json_body,
        request=httpx.Request("GET", "http://test/"),
    )


def _default_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {_BEARER}", "X-API-KEY": _API_KEY}


def _sync_resource(raw: httpx.Client) -> OrdersV2:
    return OrdersV2(
        HttpTransport(client=raw, auth=ApiKeyBearerPolicy(_API_KEY, _BEARER))
    )


def _async_resource(raw: httpx.AsyncClient) -> AsyncOrdersV2:
    return AsyncOrdersV2(
        AsyncHttpTransport(client=raw, auth=AsyncApiKeyBearerPolicy(_API_KEY, _BEARER))
    )


def _expect_v2_list(raw: Any, segment: str, response: Any) -> None:
    when(raw).request(
        "GET",
        f"/v2/portfolios/{_PORTFOLIO}/orders/{segment}",
        headers=_default_headers(),
        json=None,
        params={"orderDirection": "ALL"},
    ).thenReturn(response)


def _verify_v2_list(raw: Any, segment: str) -> None:
    verify(raw).request(
        "GET",
        f"/v2/portfolios/{_PORTFOLIO}/orders/{segment}",
        headers=_default_headers(),
        json=None,
        params={"orderDirection": "ALL"},
    )


def _assert_partial_summaries(result: Orders) -> None:
    assert isinstance(result, Orders)
    assert result.partial_execution_summaries is not None
    assert "ORD-001" in result.partial_execution_summaries
    assert isinstance(result.partial_execution_summaries["ORD-001"], Order)


# ---------------------------------------------------------------------------
# Sync — routing
# ---------------------------------------------------------------------------


class TestOrdersV2SyncRouting:
    """Sync V2 list endpoints hit /v2/portfolios/{id}/orders/{segment}."""

    @pytest.mark.parametrize(("segment", "method_name"), _LIST_SEGMENTS)
    def test_v2_path(self, segment: str, method_name: str) -> None:
        raw = mock(httpx.Client)
        _expect_v2_list(raw, segment, _make_response(_orders_json()))

        method = getattr(_sync_resource(raw), method_name)
        result = method(
            _PORTFOLIO,
            filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
        )

        assert isinstance(result, Orders)
        _verify_v2_list(raw, segment)


# ---------------------------------------------------------------------------
# Sync — full query params
# ---------------------------------------------------------------------------


class TestOrdersV2SyncFullParams:
    """Sync V2 list endpoints serialize all OrderListFilters fields."""

    @pytest.mark.parametrize(("segment", "method_name"), _LIST_SEGMENTS)
    def test_all_query_params_passed(self, segment: str, method_name: str) -> None:
        raw = mock(httpx.Client)
        expected_params = {
            "orderDirection": "SELL",
            "orderStates": ["OPEN", "EXECUTED"],
            "number": "ORD-001",
            "isin": "US67066G1040",
            "exchange": "NAD",
            "from": "2026-01-01",
            "to": "2026-03-31",
            "pageOffset": "0",
            "pageSize": "20",
            "sortDirection": "DESC",
            "sortColumns": ["creationDateTime", "number"],
        }
        when(raw).request(
            "GET",
            f"/v2/portfolios/{_PORTFOLIO}/orders/{segment}",
            headers=_default_headers(),
            json=None,
            params=expected_params,
        ).thenReturn(_make_response(_orders_json()))

        getattr(_sync_resource(raw), method_name)(
            _PORTFOLIO,
            filters=OrderListFilters(
                order_direction=OrderDirectionFilter.SELL,
                order_states=[OrderState.OPEN, OrderState.EXECUTED],
                number="ORD-001",
                isin="US67066G1040",
                exchange="NAD",
                from_date=date(2026, 1, 1),
                to_date=date(2026, 3, 31),
                page_offset=0,
                page_size=20,
                sort_direction=SortDirection.DESC,
                sort_columns=["creationDateTime", "number"],
            ),
        )

        verify(raw).request(
            "GET",
            f"/v2/portfolios/{_PORTFOLIO}/orders/{segment}",
            headers=_default_headers(),
            json=None,
            params=expected_params,
        )


# ---------------------------------------------------------------------------
# Sync — partialExecutionSummaries deserialization on all three segments
# ---------------------------------------------------------------------------


class TestOrdersV2SyncPartialExecutions:
    """V2 responses deserialize partialExecutionSummaries across all segments."""

    @pytest.mark.parametrize(("segment", "method_name"), _LIST_SEGMENTS)
    def test_partial_execution_summaries_deserialized(
        self, segment: str, method_name: str
    ) -> None:
        raw = mock(httpx.Client)
        _expect_v2_list(raw, segment, _make_response(_orders_with_summaries_json()))

        method = getattr(_sync_resource(raw), method_name)
        result = method(
            _PORTFOLIO,
            filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
        )

        _assert_partial_summaries(result)


# ---------------------------------------------------------------------------
# Sync — path validation
# ---------------------------------------------------------------------------


class TestOrdersV2SyncPathSafety:
    """V2 sync resource validates portfolio_id before path interpolation."""

    @pytest.mark.parametrize(
        "bad_id",
        ["../admin", "P-1/../../secret", "P 1", "", "P\x001"],
    )
    def test_rejects_malicious_portfolio_id(self, bad_id: str) -> None:
        raw = mock(httpx.Client)
        with pytest.raises(ValueError, match="invalid characters"):
            _sync_resource(raw).get_open_orders(
                bad_id,
                filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
            )


# ---------------------------------------------------------------------------
# Async — routing
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestOrdersV2AsyncRouting:
    """Async V2 list endpoints hit /v2/portfolios/{id}/orders/{segment}."""

    @pytest.mark.parametrize(("segment", "method_name"), _LIST_SEGMENTS)
    async def test_v2_path(self, segment: str, method_name: str) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        _expect_v2_list(raw, segment, async_future(_make_response(_orders_json())))

        method = getattr(_async_resource(raw), method_name)
        result = await method(
            _PORTFOLIO,
            filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
        )

        assert isinstance(result, Orders)
        _verify_v2_list(raw, segment)


# ---------------------------------------------------------------------------
# Async — full query params
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestOrdersV2AsyncFullParams:
    """Async V2 list endpoints serialize all OrderListFilters fields."""

    @pytest.mark.parametrize(("segment", "method_name"), _LIST_SEGMENTS)
    async def test_all_query_params_passed(
        self, segment: str, method_name: str
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        expected_params = {
            "orderDirection": "SELL",
            "orderStates": ["OPEN"],
            "number": "ORD-001",
            "isin": "US67066G1040",
            "exchange": "NAD",
            "from": "2026-01-01",
            "to": "2026-03-31",
            "pageOffset": "0",
            "pageSize": "10",
            "sortDirection": "ASC",
            "sortColumns": ["number"],
        }
        when(raw).request(
            "GET",
            f"/v2/portfolios/{_PORTFOLIO}/orders/{segment}",
            headers=_default_headers(),
            json=None,
            params=expected_params,
        ).thenReturn(async_future(_make_response(_orders_json())))

        await getattr(_async_resource(raw), method_name)(
            _PORTFOLIO,
            filters=OrderListFilters(
                order_direction=OrderDirectionFilter.SELL,
                order_states=[OrderState.OPEN],
                number="ORD-001",
                isin="US67066G1040",
                exchange="NAD",
                from_date=date(2026, 1, 1),
                to_date=date(2026, 3, 31),
                page_offset=0,
                page_size=10,
                sort_direction=SortDirection.ASC,
                sort_columns=["number"],
            ),
        )

        verify(raw).request(
            "GET",
            f"/v2/portfolios/{_PORTFOLIO}/orders/{segment}",
            headers=_default_headers(),
            json=None,
            params=expected_params,
        )


# ---------------------------------------------------------------------------
# Async — partialExecutionSummaries deserialization on all three segments
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestOrdersV2AsyncPartialExecutions:
    """Async V2 responses deserialize partialExecutionSummaries across all segments."""

    @pytest.mark.parametrize(("segment", "method_name"), _LIST_SEGMENTS)
    async def test_partial_execution_summaries_deserialized(
        self, segment: str, method_name: str
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        _expect_v2_list(
            raw, segment, async_future(_make_response(_orders_with_summaries_json()))
        )

        method = getattr(_async_resource(raw), method_name)
        result = await method(
            _PORTFOLIO,
            filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
        )

        _assert_partial_summaries(result)


# ---------------------------------------------------------------------------
# Async — path validation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
class TestOrdersV2AsyncPathSafety:
    """Async V2 resource validates portfolio_id before path interpolation."""

    @pytest.mark.parametrize(
        "bad_id",
        ["../admin", "P-1/../../secret", "P 1", "", "P\x001"],
    )
    async def test_rejects_malicious_portfolio_id(self, bad_id: str) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        with pytest.raises(ValueError, match="invalid characters"):
            await _async_resource(raw).get_open_orders(
                bad_id,
                filters=OrderListFilters(order_direction=OrderDirectionFilter.ALL),
            )


# ---------------------------------------------------------------------------
# Signature contracts — no account_id, no api_version, no _for_account
# ---------------------------------------------------------------------------

_V2_LIST_METHODS = (
    pytest.param("get_open_orders", id="get_open_orders"),
    pytest.param("get_executed_orders", id="get_executed_orders"),
    pytest.param("get_open_and_executed_orders", id="get_open_and_executed_orders"),
)


class TestOrdersV2SignatureContracts:
    """V2 resource has no account_id, no api_version, no _for_account methods."""

    @pytest.mark.parametrize("forbidden", ["account_id", "api_version"])
    @pytest.mark.parametrize("method_name", _V2_LIST_METHODS)
    @pytest.mark.parametrize(
        "resource_cls", [OrdersV2, AsyncOrdersV2], ids=["sync", "async"]
    )
    def test_forbidden_param_absent(
        self, method_name: str, resource_cls: type, forbidden: str
    ) -> None:
        sig = inspect.signature(getattr(resource_cls, method_name))
        assert forbidden not in sig.parameters

    @pytest.mark.parametrize(
        "resource_cls", [OrdersV2, AsyncOrdersV2], ids=["sync", "async"]
    )
    def test_no_for_account_methods(self, resource_cls: type) -> None:
        method_names = [m for m in dir(resource_cls) if "_for_account" in m]
        assert method_names == []
