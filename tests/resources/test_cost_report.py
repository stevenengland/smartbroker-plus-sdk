"""Tests for the CostReports resource."""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

import inspect
from typing import cast

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_api import CostReport, CostReportPositionType, InstrumentType
from smartbroker_plus_api._resources._cost_report import AsyncCostReports, CostReports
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
_EXANTE_ID = "exante-abc-123"
_COST_REPORT_PATH = f"/v1/portfolios/{_PORTFOLIO}/orders/costreport/{_EXANTE_ID}"

_INVALID_PATH_CASES = (
    ("", _EXANTE_ID, "portfolio_id.*invalid characters"),
    ("P/1", _EXANTE_ID, "portfolio_id.*invalid characters"),
    (_PORTFOLIO, "", "exante_request_id.*invalid characters"),
    (_PORTFOLIO, "exante/abc", "exante_request_id.*invalid characters"),
)
_INVALID_PATH_IDS = (
    "empty-portfolio",
    "slash-portfolio",
    "empty-exante",
    "slash-exante",
)


def _cost_report_json() -> dict[str, object]:
    return {
        "orderData": {
            "depotNumber": "12345678",
            "accountNumber": "0987654321",
            "quotation": "UNIT",
            "isin": "US67066G1040",
            "exchange": "XETRA",
            "instrumentType": "SHARE",
            "numbers": "10",
            "price": "450.00",
            "tradeCurrency": "EUR",
        },
        "costsData": [
            {
                "positionType": "SUM_ENTRYCOSTS",
                "amount": "12.50",
                "percentage": "0.50",
            }
        ],
        "costsOnReturnData": [],
    }


def _make_response(json_body: object) -> httpx.Response:
    return httpx.Response(
        200,
        json=json_body,
        request=httpx.Request("GET", "http://test/"),
    )


def _default_headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {_BEARER}", "X-API-KEY": _API_KEY}


class _SyncAdapter:
    """Thin wrapper turning sync calls into awaitable results."""

    def __init__(self) -> None:
        raw = mock(httpx.Client)
        when(raw).request(...).thenReturn(_make_response(_cost_report_json()))
        self.resource = CostReports(
            HttpTransport(client=raw, auth=ApiKeyBearerPolicy(_API_KEY, _BEARER)),
        )
        self.raw_client = raw

    async def get_cost_estimation(
        self, portfolio_id: str, exante_request_id: str
    ) -> CostReport:
        return self.resource.get_cost_estimation(portfolio_id, exante_request_id)


class _AsyncAdapter:
    """Thin wrapper preserving the async call path."""

    def __init__(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).request(...).thenReturn(
            async_future(_make_response(_cost_report_json())),
        )
        self.resource = AsyncCostReports(
            AsyncHttpTransport(
                client=raw, auth=AsyncApiKeyBearerPolicy(_API_KEY, _BEARER)
            ),
        )
        self.raw_client = raw

    async def get_cost_estimation(
        self, portfolio_id: str, exante_request_id: str
    ) -> CostReport:
        return await self.resource.get_cost_estimation(portfolio_id, exante_request_id)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "make_adapter",
    [_SyncAdapter, _AsyncAdapter],
    ids=["sync", "async"],
)
class TestCostReportsResource:
    """Sync and async CostReports resource calls transport correctly and deserializes."""

    async def test_get_cost_estimation_calls_correct_path(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()
        await adapter.get_cost_estimation(_PORTFOLIO, _EXANTE_ID)

        verify(adapter.raw_client).request(
            "GET",
            _COST_REPORT_PATH,
            headers=_default_headers(),
            json=None,
            params=None,
        )

    async def test_get_cost_estimation_returns_deserialized_model(
        self,
        make_adapter: type[_SyncAdapter] | type[_AsyncAdapter],
    ) -> None:
        adapter = make_adapter()
        result = await adapter.get_cost_estimation(_PORTFOLIO, _EXANTE_ID)

        assert isinstance(result, CostReport)
        assert result.order_data is not None
        assert result.order_data.isin == "US67066G1040"
        assert result.order_data.instrument_type == InstrumentType.SHARE
        assert len(result.costs_data) == 1
        assert (
            result.costs_data[0].position_type == CostReportPositionType.SUM_ENTRYCOSTS
        )
        assert result.costs_data[0].amount == "12.50"
        assert result.costs_on_return_data == []


class TestCostReportPathSafety:
    """Path segments are validated before URL interpolation."""

    @pytest.mark.parametrize(
        ("portfolio_id", "exante_request_id", "match_pattern"),
        _INVALID_PATH_CASES,
        ids=_INVALID_PATH_IDS,
    )
    def test_sync_rejects_invalid_path_segments(
        self, portfolio_id: str, exante_request_id: str, match_pattern: str
    ) -> None:
        raw = mock(httpx.Client)
        resource = CostReports(
            HttpTransport(client=raw, auth=ApiKeyBearerPolicy(_API_KEY, _BEARER))
        )
        with pytest.raises(ValueError, match=match_pattern):
            resource.get_cost_estimation(portfolio_id, exante_request_id)

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("portfolio_id", "exante_request_id", "match_pattern"),
        _INVALID_PATH_CASES,
        ids=_INVALID_PATH_IDS,
    )
    async def test_async_rejects_invalid_path_segments(
        self, portfolio_id: str, exante_request_id: str, match_pattern: str
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        resource = AsyncCostReports(
            AsyncHttpTransport(
                client=raw, auth=AsyncApiKeyBearerPolicy(_API_KEY, _BEARER)
            )
        )
        with pytest.raises(ValueError, match=match_pattern):
            await resource.get_cost_estimation(portfolio_id, exante_request_id)


def test_get_cost_estimation_is_coroutine() -> None:
    raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
    resource = AsyncCostReports(
        AsyncHttpTransport(client=raw, auth=AsyncApiKeyBearerPolicy(_API_KEY, _BEARER))
    )
    assert inspect.iscoroutinefunction(resource.get_cost_estimation)
