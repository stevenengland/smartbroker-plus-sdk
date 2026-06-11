"""Pure-helper tests for the Portfolios request builders.

No httpx, no mockito — just assertions over the descriptor returned by
``build_*_request`` functions.
"""

import dataclasses

import pytest

from smartbroker_plus_sdk._models._portfolios import Portfolio
from smartbroker_plus_sdk._resources._portfolios_requests import (
    build_get_portfolios_request,
    prepare_get_portfolios,
)
from smartbroker_plus_sdk._resources._request import ResourceRequest


class TestBuildGetPortfoliosRequest:
    """``build_get_portfolios_request`` describes ``GET /b2b/api/v1/portfolios``."""

    def test_builds_expected_descriptor(self) -> None:
        assert build_get_portfolios_request() == ResourceRequest(
            method="GET", path="/b2b/api/v1/portfolios"
        )

    def test_descriptor_is_frozen(self) -> None:
        req = build_get_portfolios_request()
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(req, "method", "POST")


def test_prepare_get_portfolios_returns_request_and_model() -> None:
    # when
    req, model = prepare_get_portfolios()
    # then
    assert req == ResourceRequest(method="GET", path="/b2b/api/v1/portfolios")
    assert model is Portfolio
