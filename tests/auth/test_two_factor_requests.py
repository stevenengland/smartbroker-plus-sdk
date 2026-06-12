"""Pure-helper tests for the 2FA request builders.

No httpx, no mockito — just assertions over the ResourceRequest returned
by each ``build_*_request`` function.
"""

# Exercises internal OAuth layer; retains internal imports per public-surface exception rule (see issue #45).

import pytest

from smartbroker_plus_sdk._auth._two_factor_requests import (
    build_create_token_request,
    build_get_token_request,
    build_get_token_status_request,
    build_invalidate_token_request,
    build_is_token_valid_request,
    build_refresh_token_request,
)
from smartbroker_plus_sdk._auth._two_factor_requests import (
    prepare_create_token,
    prepare_get_token,
    prepare_get_token_status,
    prepare_invalidate_token,
    prepare_is_token_valid,
    prepare_refresh_token,
)
from smartbroker_plus_sdk import Token, TokenStatus
from smartbroker_plus_sdk._resources._request import ResourceRequest

_BASE = "/token-service/api/v1"
_BASE_URL = "https://api.example.com"
_TOKEN_ID = "tok-1"
_BEARER = "access_123"
_DEVICE_ID = "dev-uuid"
_TWO_FA = "2fa-uuid"


class TestBuildCreateTokenRequest:
    """build_create_token_request describes POST to token-service root."""

    def test_minimal(self) -> None:
        req = build_create_token_request(_BASE, _BEARER)
        assert req == ResourceRequest(
            method="POST",
            path=f"{_BASE}/",
            headers={"Authorization": f"Bearer {_BEARER}"},
        )

    def test_with_device_id(self) -> None:
        req = build_create_token_request(_BASE, _BEARER, device_id=_DEVICE_ID)
        assert req.headers == {
            "Authorization": f"Bearer {_BEARER}",
            "X-DEVICE-ID": _DEVICE_ID,
        }

    def test_frozen(self) -> None:
        import dataclasses

        req = build_create_token_request(_BASE, _BEARER)
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(req, "method", "GET")


class TestBuildGetTokenStatusRequest:
    """build_get_token_status_request describes GET /{token_id}/status."""

    def test_builds_descriptor(self) -> None:
        req = build_get_token_status_request(_BASE, _TOKEN_ID, _BEARER)
        assert req == ResourceRequest(
            method="GET",
            path=f"{_BASE}/{_TOKEN_ID}/status",
            headers={"Authorization": f"Bearer {_BEARER}"},
        )


class TestBuildRefreshTokenRequest:
    """build_refresh_token_request describes PATCH /{token_id}."""

    def test_minimal(self) -> None:
        req = build_refresh_token_request(_BASE, _TOKEN_ID, _BEARER)
        assert req == ResourceRequest(
            method="PATCH",
            path=f"{_BASE}/{_TOKEN_ID}",
            headers={"Authorization": f"Bearer {_BEARER}"},
        )

    def test_with_device_id(self) -> None:
        req = build_refresh_token_request(
            _BASE, _TOKEN_ID, _BEARER, device_id=_DEVICE_ID
        )
        assert req.headers == {
            "Authorization": f"Bearer {_BEARER}",
            "X-DEVICE-ID": _DEVICE_ID,
        }


class TestBuildInvalidateTokenRequest:
    """build_invalidate_token_request describes DELETE /{token_id}."""

    def test_builds_descriptor(self) -> None:
        req = build_invalidate_token_request(_BASE, _TOKEN_ID, _BEARER)
        assert req == ResourceRequest(
            method="DELETE",
            path=f"{_BASE}/{_TOKEN_ID}",
            headers={"Authorization": f"Bearer {_BEARER}"},
        )


class TestBuildGetTokenRequest:
    """build_get_token_request describes GET /{token_id} with absolute URL."""

    def test_builds_descriptor(self) -> None:
        req = build_get_token_request(_BASE, _BASE_URL, _TOKEN_ID, _BEARER)
        assert req == ResourceRequest(
            method="GET",
            path=f"{_BASE_URL}{_BASE}/{_TOKEN_ID}",
            headers={"Authorization": f"Bearer {_BEARER}"},
        )

    def test_raises_on_unsafe_token_id(self) -> None:
        with pytest.raises(ValueError):
            build_get_token_request(_BASE, _BASE_URL, "../../../etc/passwd", _BEARER)


class TestBuildIsTokenValidRequest:
    """build_is_token_valid_request describes GET /token-info with 2FA header."""

    def test_builds_descriptor(self) -> None:
        req = build_is_token_valid_request(_BASE, _BASE_URL, _TWO_FA, _BEARER)
        assert req == ResourceRequest(
            method="GET",
            path=f"{_BASE_URL}{_BASE}/token-info",
            headers={
                "Authorization": f"Bearer {_BEARER}",
                "X-2FA-TOKEN": _TWO_FA,
            },
        )


class TestPrepareCreateToken:
    """prepare_create_token wraps build + Token model, folding the debug log."""

    def test_returns_request_and_model(self) -> None:
        req, model = prepare_create_token(_BASE, _BEARER, device_id=_DEVICE_ID)
        assert req == build_create_token_request(_BASE, _BEARER, device_id=_DEVICE_ID)
        assert model is Token


class TestPrepareGetTokenStatus:
    """prepare_get_token_status wraps build + TokenStatus model."""

    def test_returns_request_and_model(self) -> None:
        req, model = prepare_get_token_status(_BASE, _TOKEN_ID, _BEARER)
        assert req == build_get_token_status_request(_BASE, _TOKEN_ID, _BEARER)
        assert model is TokenStatus


class TestPrepareRefreshToken:
    """prepare_refresh_token wraps build + Token model."""

    def test_returns_request_and_model(self) -> None:
        req, model = prepare_refresh_token(
            _BASE, _TOKEN_ID, _BEARER, device_id=_DEVICE_ID
        )
        assert req == build_refresh_token_request(
            _BASE, _TOKEN_ID, _BEARER, device_id=_DEVICE_ID
        )
        assert model is Token


class TestPrepareInvalidateToken:
    """prepare_invalidate_token wraps build with the void (req, None) shape."""

    def test_returns_request_and_none(self) -> None:
        req, model = prepare_invalidate_token(_BASE, _TOKEN_ID, _BEARER)
        assert req == build_invalidate_token_request(_BASE, _TOKEN_ID, _BEARER)
        assert model is None


class TestPrepareGetToken:
    """prepare_get_token wraps build + Token model (absolute URL, no log)."""

    def test_returns_request_and_model(self) -> None:
        req, model = prepare_get_token(_BASE, _BASE_URL, _TOKEN_ID, _BEARER)
        assert req == build_get_token_request(_BASE, _BASE_URL, _TOKEN_ID, _BEARER)
        assert model is Token

    def test_propagates_unsafe_token_id(self) -> None:
        with pytest.raises(ValueError):
            prepare_get_token(_BASE, _BASE_URL, "../../../etc/passwd", _BEARER)


class TestPrepareIsTokenValid:
    """prepare_is_token_valid wraps build with the void (req, None) shape."""

    def test_returns_request_and_none(self) -> None:
        req, model = prepare_is_token_valid(_BASE, _BASE_URL, _TWO_FA, _BEARER)
        assert req == build_is_token_valid_request(_BASE, _BASE_URL, _TWO_FA, _BEARER)
        assert model is None
