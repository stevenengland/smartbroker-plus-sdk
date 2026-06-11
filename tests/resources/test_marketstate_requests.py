"""Pure-helper tests for the Marketstate request builders.

No httpx, no mockito — just assertions over the descriptor returned by
``build_*_request`` functions and the path-segment guard.
"""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

import dataclasses

import pytest

from smartbroker_plus_sdk._models._marketstate import Marketstate as MarketstateModel
from smartbroker_plus_sdk._resources._marketstate_requests import (
    build_get_crypto_prices_request,
    prepare_get_crypto_prices,
)
from smartbroker_plus_sdk._resources._request import ResourceRequest


class TestBuildGetCryptoPricesRequest:
    """``build_get_crypto_prices_request`` builds the descriptor and guards isin."""

    def test_builds_expected_descriptor(self) -> None:
        assert build_get_crypto_prices_request("DE000A0KRJS4") == ResourceRequest(
            method="GET",
            path="/b2b/api/v1/marketstate",
            query_params={"isin": "DE000A0KRJS4"},
        )

    def test_descriptor_is_frozen(self) -> None:
        req = build_get_crypto_prices_request("DE000A0KRJS4")
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(req, "method", "POST")

    @pytest.mark.parametrize(
        "bad_isin",
        [
            pytest.param("", id="empty"),
            pytest.param("   ", id="whitespace-only"),
            pytest.param("DE 000A0KRJS4", id="space-in"),
            pytest.param("DE/000A0KRJS4", id="slash"),
            pytest.param("DE\n000A0KRJS4", id="newline"),
            pytest.param("../evil", id="traversal"),
        ],
    )
    def test_rejects_invalid_isin(self, bad_isin: str) -> None:
        with pytest.raises(ValueError, match="isin"):
            build_get_crypto_prices_request(bad_isin)


def test_prepare_get_crypto_prices_returns_request_and_model() -> None:
    # when
    req, model = prepare_get_crypto_prices("DE000A0KRJS4")
    # then
    assert req == ResourceRequest(
        method="GET",
        path="/b2b/api/v1/marketstate",
        query_params={"isin": "DE000A0KRJS4"},
    )
    assert model is MarketstateModel


def test_prepare_get_crypto_prices_rejects_invalid_isin() -> None:
    with pytest.raises(ValueError, match="isin"):
        prepare_get_crypto_prices("")
