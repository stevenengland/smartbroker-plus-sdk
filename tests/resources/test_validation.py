"""An identifier interpolated into a request path is checked before anything is sent."""

import pytest

from tests._fake_broker import (
    FakeBroker,
)
from tests._public_client import (
    wire_client,
)

_EXANTE = "exante-abc-123"
_COST_REPORT_ROUTE = "/b2b/api/v1/portfolios/{portfolio}/orders/costreport/{exante}"


def _cost_reports() -> FakeBroker:
    broker = FakeBroker()
    broker.on("GET", _COST_REPORT_ROUTE, json={})
    return broker


class TestPathSegmentValidation:
    """Unsafe identifiers are refused unsent; safe ones reach the path verbatim."""

    @pytest.mark.parametrize(
        "bad_id",
        [
            "../admin",
            "P-1/../../secret",
            "P 1",
            "",
            "P\x001",
            "P-1\n",
            "ok\r",
            "tab\there",
        ],
    )
    def test_rejects_unsafe_segments_without_sending(self, bad_id: str) -> None:
        broker = _cost_reports()

        with pytest.raises(ValueError, match="invalid characters"):
            wire_client(broker).cost_report.get_cost_estimation(bad_id, _EXANTE)

        assert broker.requests == []

    @pytest.mark.parametrize(
        "good_id",
        ["P-1", "portfolio_123", "ABC", "123", "a-b-c", "under_score"],
    )
    def test_accepts_valid_segments_verbatim(self, good_id: str) -> None:
        broker = _cost_reports()

        wire_client(broker).cost_report.get_cost_estimation(good_id, _EXANTE)

        assert [request.url.path for request in broker.requests] == [
            f"/b2b/api/v1/portfolios/{good_id}/orders/costreport/{_EXANTE}",
        ]
