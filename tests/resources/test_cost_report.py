"""Wire-level tests for ``client.cost_report``, sync and async."""

import pytest

from smartbroker_plus_sdk import (
    CostReport,
    CostReportPositionType,
    InstrumentType,
)
from tests._fake_broker import (
    FakeBroker,
)
from tests._public_client import (
    BASE_URL,
    async_wire_client,
    wire_client,
)
from tests.resources._stub_credentials import (
    default_headers,
)

_PORTFOLIO = "P-1"
_EXANTE_ID = "exante-abc-123"
_COST_REPORT_ROUTE = "/b2b/api/v1/portfolios/{portfolio}/orders/costreport/{exante}"
_COST_REPORT_PATH = (
    f"/b2b/api/v1/portfolios/{_PORTFOLIO}/orders/costreport/{_EXANTE_ID}"
)

_INVALID_PATH_CASES = (
    pytest.param("", _EXANTE_ID, "portfolio_id.*invalid characters", id="empty-pf"),
    pytest.param("P/1", _EXANTE_ID, "portfolio_id.*invalid characters", id="slash-pf"),
    pytest.param(
        _PORTFOLIO, "", "exante_request_id.*invalid characters", id="empty-exante"
    ),
    pytest.param(
        _PORTFOLIO,
        "exante/abc",
        "exante_request_id.*invalid characters",
        id="slash-exante",
    ),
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


async def _get_cost_estimation(
    flavour: str,
    portfolio_id: str = _PORTFOLIO,
    exante_request_id: str = _EXANTE_ID,
) -> tuple[CostReport, FakeBroker]:
    broker = FakeBroker()
    broker.on("GET", _COST_REPORT_ROUTE, json=_cost_report_json())
    if flavour == "sync":
        client = wire_client(broker)
        result = client.cost_report.get_cost_estimation(portfolio_id, exante_request_id)
        return result, broker
    async_result = await async_wire_client(broker).cost_report.get_cost_estimation(
        portfolio_id, exante_request_id
    )
    return async_result, broker


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", ["sync", "async"])
class TestGetCostEstimation:
    """``cost_report.get_cost_estimation`` fetches one ex-ante cost report."""

    async def test_sends_get_to_cost_report_path(self, flavour: str) -> None:
        _, broker = await _get_cost_estimation(flavour)

        sent = broker.requests
        assert [(request.method, str(request.url)) for request in sent] == [
            ("GET", f"{BASE_URL}{_COST_REPORT_PATH}"),
        ]
        assert sent[0].headers["Authorization"] == default_headers()["Authorization"]
        assert sent[0].content == b""

    async def test_returns_deserialized_model(self, flavour: str) -> None:
        result, _ = await _get_cost_estimation(flavour)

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

    @pytest.mark.parametrize(
        ("portfolio_id", "exante_request_id", "match_pattern"),
        _INVALID_PATH_CASES,
    )
    async def test_rejects_invalid_path_segments(
        self,
        flavour: str,
        portfolio_id: str,
        exante_request_id: str,
        match_pattern: str,
    ) -> None:
        with pytest.raises(ValueError, match=match_pattern):
            await _get_cost_estimation(flavour, portfolio_id, exante_request_id)
