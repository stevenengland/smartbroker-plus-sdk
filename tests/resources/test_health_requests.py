"""Pure-helper tests for the Health request builder.

No httpx, no mockito — just assertions over the descriptor returned by
``build_*_request`` functions.
"""

# Exercises internal resource layer; retains internal imports per public-surface exception rule (see issue #45).

import dataclasses

import pytest

from smartbroker_plus_sdk._resources._health_requests import (
    build_check_health_request,
    prepare_check,
)
from smartbroker_plus_sdk._resources._request import ResourceRequest


class TestBuildCheckHealthRequest:
    """``build_check_health_request`` describes ``GET /b2b/api/v1/health``."""

    def test_builds_expected_descriptor(self) -> None:
        assert build_check_health_request() == ResourceRequest(
            method="GET", path="/b2b/api/v1/health"
        )

    def test_descriptor_is_frozen(self) -> None:
        req = build_check_health_request()
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(req, "method", "POST")


def test_prepare_check_returns_request_and_none_model() -> None:
    # when
    req, model = prepare_check()
    # then
    assert req == ResourceRequest(method="GET", path="/b2b/api/v1/health")
    assert model is None
