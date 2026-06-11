"""Pure-helper tests for the Cost Report request builders.

No httpx, no mockito — just assertions over the descriptor returned by
``build_*_request`` functions.
"""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

import dataclasses

import pytest

from smartbroker_plus_sdk._models._cost_report import CostReport
from smartbroker_plus_sdk._resources._cost_report_requests import (
    build_get_cost_estimation_request,
    cost_report_path,
    prepare_get_cost_estimation,
)
from smartbroker_plus_sdk._resources._request import ResourceRequest

_PORTFOLIO = "P-1"
_EXANTE_ID = "exante-abc-123"
_EXPECTED_PATH = f"/b2b/api/v1/portfolios/{_PORTFOLIO}/orders/costreport/{_EXANTE_ID}"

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


class TestCostReportPath:
    """``cost_report_path`` builds the expected URL path and rejects invalid segments."""

    def test_builds_expected_path(self) -> None:
        assert cost_report_path(_PORTFOLIO, _EXANTE_ID) == _EXPECTED_PATH

    @pytest.mark.parametrize(
        ("portfolio_id", "exante_request_id", "match_pattern"),
        _INVALID_PATH_CASES,
        ids=_INVALID_PATH_IDS,
    )
    def test_rejects_invalid_path_segments(
        self, portfolio_id: str, exante_request_id: str, match_pattern: str
    ) -> None:
        with pytest.raises(ValueError, match=match_pattern):
            cost_report_path(portfolio_id, exante_request_id)


class TestBuildGetCostEstimationRequest:
    """``build_get_cost_estimation_request`` describes ``GET /v1/portfolios/{id}/orders/costreport/{id}``."""

    def test_builds_expected_descriptor(self) -> None:
        assert build_get_cost_estimation_request(
            _PORTFOLIO, _EXANTE_ID
        ) == ResourceRequest(method="GET", path=_EXPECTED_PATH)

    def test_descriptor_is_frozen(self) -> None:
        req = build_get_cost_estimation_request(_PORTFOLIO, _EXANTE_ID)
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(req, "method", "POST")


def test_prepare_get_cost_estimation_returns_request_and_model() -> None:
    # when
    req, model = prepare_get_cost_estimation(_PORTFOLIO, _EXANTE_ID)
    # then
    assert req == ResourceRequest(method="GET", path=_EXPECTED_PATH)
    assert model is CostReport


def test_prepare_get_cost_estimation_rejects_invalid_segments() -> None:
    with pytest.raises(ValueError, match="portfolio_id.*invalid characters"):
        prepare_get_cost_estimation("P/1", _EXANTE_ID)
