"""Pure-helper tests for the Tradeability request builders.

No httpx, no mockito — just assertions over the descriptor returned by
``build_check_tradeability_request`` and the validation guards it runs.
"""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

import dataclasses
from typing import Optional

import pytest

from smartbroker_plus_sdk._models._common import ApiVersion
from smartbroker_plus_sdk._models._tradeability import Tradeability
from smartbroker_plus_sdk._resources._request import ResourceRequest
from smartbroker_plus_sdk._resources._tradeability_requests import (
    build_check_tradeability_request,
    prepare_check_tradeability,
)

_PID = "P-1"
_ISIN = "US67066G1040"


class TestBuildCheckTradeabilityRequestV2:
    """V2 descriptor shape — the default version."""

    def test_default_path_no_params(self) -> None:
        assert build_check_tradeability_request(
            _PID, _ISIN, api_version=ApiVersion.V2
        ) == ResourceRequest(
            method="GET",
            path=f"/b2b/api/v2/portfolios/{_PID}/tradeability/{_ISIN}",
            query_params=None,
        )

    @pytest.mark.parametrize(
        "check_portfolio,expected",
        [(True, "true"), (False, "false")],
    )
    def test_check_portfolio_param(self, check_portfolio: bool, expected: str) -> None:
        req = build_check_tradeability_request(
            _PID, _ISIN, api_version=ApiVersion.V2, check_portfolio=check_portfolio
        )
        assert req.path == f"/b2b/api/v2/portfolios/{_PID}/tradeability/{_ISIN}"
        assert req.query_params == {"checkPortfolio": expected}

    def test_account_scoped_path(self) -> None:
        req = build_check_tradeability_request(
            _PID, _ISIN, api_version=ApiVersion.V2, account_id="ACC-99"
        )
        assert (
            req.path
            == f"/b2b/api/v2/portfolios/{_PID}/account/ACC-99/tradeability/{_ISIN}"
        )
        assert req.query_params is None

    def test_account_scoped_with_check_portfolio(self) -> None:
        req = build_check_tradeability_request(
            _PID,
            _ISIN,
            api_version=ApiVersion.V2,
            account_id="ACC-99",
            check_portfolio=True,
        )
        assert (
            req.path
            == f"/b2b/api/v2/portfolios/{_PID}/account/ACC-99/tradeability/{_ISIN}"
        )
        assert req.query_params == {"checkPortfolio": "true"}


class TestBuildCheckTradeabilityRequestV1:
    """V1 descriptor shape — legacy path, isin in query params."""

    def test_v1_path_and_params(self) -> None:
        assert build_check_tradeability_request(
            _PID, _ISIN, api_version=ApiVersion.V1
        ) == ResourceRequest(
            method="GET",
            path=f"/b2b/api/v1/portfolios/{_PID}/orders/tradeability",
            query_params={"isin": _ISIN},
        )

    def test_v1_with_check_portfolio(self) -> None:
        req = build_check_tradeability_request(
            _PID, _ISIN, api_version=ApiVersion.V1, check_portfolio=False
        )
        assert req.query_params == {"isin": _ISIN, "checkPortfolio": "false"}

    def test_v1_with_account_id_raises(self) -> None:
        with pytest.raises(ValueError, match="not available in V1"):
            build_check_tradeability_request(
                _PID,
                _ISIN,
                api_version=ApiVersion.V1,
                account_id="ACC-99",
            )


class TestBuildCheckTradeabilityRequestFrozen:
    def test_descriptor_is_frozen(self) -> None:
        req = build_check_tradeability_request(_PID, _ISIN, api_version=ApiVersion.V2)
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(req, "method", "POST")


class TestBuildCheckTradeabilityPathSafety:
    """Path segments are validated before URL interpolation."""

    @pytest.mark.parametrize(
        "bad_id",
        ["../admin", "P-1/../../secret", "P 1", "", "P\x001"],
    )
    def test_rejects_malicious_portfolio_id(self, bad_id: str) -> None:
        with pytest.raises(ValueError, match="portfolio_id.*invalid characters"):
            build_check_tradeability_request(bad_id, _ISIN, api_version=ApiVersion.V2)

    @pytest.mark.parametrize(
        "bad_isin",
        ["../evil", "US 123", ""],
    )
    def test_rejects_malicious_isin(self, bad_isin: str) -> None:
        with pytest.raises(ValueError, match="isin.*invalid characters"):
            build_check_tradeability_request(_PID, bad_isin, api_version=ApiVersion.V2)

    def test_rejects_malicious_account_id(self) -> None:
        with pytest.raises(ValueError, match="account_id.*invalid characters"):
            build_check_tradeability_request(
                _PID,
                _ISIN,
                api_version=ApiVersion.V2,
                account_id="../evil",
            )

    @pytest.mark.parametrize("account_id", [None, "ACC-99"])
    def test_accepts_valid_account_id(self, account_id: Optional[str]) -> None:
        req = build_check_tradeability_request(
            _PID, _ISIN, api_version=ApiVersion.V2, account_id=account_id
        )
        assert req.method == "GET"


class TestPrepareCheckTradeability:
    """``prepare_check_tradeability`` returns the request and response model."""

    def test_v2_returns_request_and_model(self) -> None:
        # when
        req, model = prepare_check_tradeability(_PID, _ISIN, api_version=ApiVersion.V2)
        # then
        assert req == ResourceRequest(
            method="GET",
            path=f"/b2b/api/v2/portfolios/{_PID}/tradeability/{_ISIN}",
            query_params=None,
        )
        assert model is Tradeability

    def test_v2_account_scoped_returns_request_and_model(self) -> None:
        # when
        req, model = prepare_check_tradeability(
            _PID, _ISIN, api_version=ApiVersion.V2, account_id="ACC-99"
        )
        # then
        assert (
            req.path
            == f"/b2b/api/v2/portfolios/{_PID}/account/ACC-99/tradeability/{_ISIN}"
        )
        assert model is Tradeability

    def test_v1_returns_request_and_model(self) -> None:
        # when
        req, model = prepare_check_tradeability(_PID, _ISIN, api_version=ApiVersion.V1)
        # then
        assert req == ResourceRequest(
            method="GET",
            path=f"/b2b/api/v1/portfolios/{_PID}/orders/tradeability",
            query_params={"isin": _ISIN},
        )
        assert model is Tradeability

    def test_v1_with_account_id_raises(self) -> None:
        with pytest.raises(ValueError, match="not available in V1"):
            prepare_check_tradeability(
                _PID, _ISIN, api_version=ApiVersion.V1, account_id="ACC-99"
            )
