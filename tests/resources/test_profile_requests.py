"""Pure-helper tests for the Profile request builders.

No httpx, no mockito — just assertions over the descriptor returned by
``build_*_request`` functions.
"""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

import dataclasses

import pytest

from smartbroker_plus_sdk._models._profile import CustomerProfileAccountNumbers
from smartbroker_plus_sdk._resources._profile_requests import (
    build_get_account_numbers_request,
    prepare_get_account_numbers,
)
from smartbroker_plus_sdk._resources._request import ResourceRequest


class TestBuildGetAccountNumbersRequest:
    """``build_get_account_numbers_request`` describes the profile endpoint."""

    def test_builds_expected_descriptor(self) -> None:
        assert build_get_account_numbers_request() == ResourceRequest(
            method="GET", path="/b2b/api/v1/profiles/me/account-numbers"
        )

    def test_descriptor_is_frozen(self) -> None:
        req = build_get_account_numbers_request()
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(req, "method", "POST")


def test_prepare_get_account_numbers_returns_request_and_model() -> None:
    # when
    req, model = prepare_get_account_numbers()
    # then
    assert req == ResourceRequest(
        method="GET", path="/b2b/api/v1/profiles/me/account-numbers"
    )
    assert model is CustomerProfileAccountNumbers
