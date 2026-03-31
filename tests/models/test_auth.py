"""Tests for OAuth2 token response model."""

import pytest
from pydantic import ValidationError

from smartbroker_plus_api.models.auth import TokenResponse


class TestTokenResponse:
    """TokenResponse model validates token endpoint responses."""

    def test_valid_token_response(self) -> None:
        token = TokenResponse(
            access_token="abc123",
            refresh_token="xyz789",
            expires_in=300,
            token_type="Bearer",
        )
        assert token.access_token == "abc123"
        assert token.refresh_token == "xyz789"
        assert token.expires_in == 300
        assert token.token_type == "Bearer"

    def test_deserializes_from_json(self) -> None:
        raw = {
            "access_token": "access_abc",
            "refresh_token": "refresh_xyz",
            "expires_in": 600,
            "token_type": "Bearer",
        }
        token = TokenResponse.model_validate(raw)
        assert token.access_token == "access_abc"
        assert token.refresh_token == "refresh_xyz"
        assert token.expires_in == 600

    def test_round_trip_serialization(self) -> None:
        token = TokenResponse(
            access_token="a",
            refresh_token="r",
            expires_in=300,
            token_type="Bearer",
        )
        raw = token.model_dump()
        restored = TokenResponse.model_validate(raw)
        assert restored == token

    def test_rejects_missing_access_token(self) -> None:
        with pytest.raises(ValidationError):
            TokenResponse.model_validate(
                {
                    "refresh_token": "r",
                    "expires_in": 300,
                    "token_type": "Bearer",
                }
            )

    def test_rejects_missing_refresh_token(self) -> None:
        with pytest.raises(ValidationError):
            TokenResponse.model_validate(
                {
                    "access_token": "a",
                    "expires_in": 300,
                    "token_type": "Bearer",
                }
            )

    def test_rejects_missing_expires_in(self) -> None:
        with pytest.raises(ValidationError):
            TokenResponse.model_validate(
                {
                    "access_token": "a",
                    "refresh_token": "r",
                    "token_type": "Bearer",
                }
            )
