"""Tests for OAuth2 authentication models."""

import pytest
from pydantic import ValidationError

from smartbroker_plus_api._models._auth import (
    ApprovalRequiredError,
    Token,
    TokenResponse,
    TokenStatus,
)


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


class TestTokenStatus:
    """TokenStatus enum matches the token-service API statuses."""

    def test_all_statuses_present(self) -> None:
        assert TokenStatus.APPROVED.value == "APPROVED"
        assert TokenStatus.PENDING.value == "PENDING"
        assert TokenStatus.INVALIDATED.value == "INVALIDATED"
        assert TokenStatus.GRACE_PERIOD.value == "GRACE_PERIOD"

    def test_exactly_four_members(self) -> None:
        assert len(TokenStatus) == 4


class TestToken:
    """Token model validates token-service API responses."""

    def test_valid_token(self) -> None:
        token = Token.model_validate(
            {
                "id": "64aedd1b-0fbb-4304-83cb-f4bbb43e5d4d",
                "profileId": "22d69f9f-1705-4010-9f48-b0e7e4c9bae8",
                "status": "PENDING",
                "iat": 1727798768,
                "exp": 1727800568,
            }
        )
        assert token.id == "64aedd1b-0fbb-4304-83cb-f4bbb43e5d4d"
        assert token.status == TokenStatus.PENDING
        assert token.iat == 1727798768
        assert token.exp == 1727800568

    def test_deserializes_from_api_response(self) -> None:
        raw = {
            "id": "64aedd1b-0fbb-4304-83cb-f4bbb43e5d4d",
            "profileId": "22d69f9f-1705-4010-9f48-b0e7e4c9bae8",
            "status": "PENDING",
            "iat": 1727798768,
            "exp": 1727800568,
        }
        token = Token.model_validate(raw)
        assert token.id == "64aedd1b-0fbb-4304-83cb-f4bbb43e5d4d"
        assert token.profile_id == "22d69f9f-1705-4010-9f48-b0e7e4c9bae8"
        assert token.status == TokenStatus.PENDING

    def test_optional_fields_default_to_none(self) -> None:
        token = Token(iat=1000, exp=2000)
        assert token.id is None
        assert token.profile_id is None
        assert token.device_id is None
        assert token.status is None

    def test_rejects_missing_iat(self) -> None:
        with pytest.raises(ValidationError):
            Token.model_validate({"exp": 2000})

    def test_rejects_missing_exp(self) -> None:
        with pytest.raises(ValidationError):
            Token.model_validate({"iat": 1000})

    def test_round_trip_serialization(self) -> None:
        token = Token(
            id="abc",
            status=TokenStatus.APPROVED,
            iat=1000,
            exp=2000,
        )
        raw = token.model_dump(by_alias=True)
        restored = Token.model_validate(raw)
        assert restored == token


class TestApprovalRequiredError:
    """ApprovalRequiredError model for 418 responses."""

    def test_valid_error(self) -> None:
        error = ApprovalRequiredError.model_validate(
            {
                "token": {"iat": 1000, "exp": 2000, "status": "PENDING"},
                "transactionId": "txn-uuid-123",
            }
        )
        assert error.transaction_id == "txn-uuid-123"
        assert error.token.status == TokenStatus.PENDING

    def test_deserializes_from_api_response(self) -> None:
        raw = {
            "token": {
                "id": "tok-1",
                "status": "PENDING",
                "iat": 1000,
                "exp": 2000,
            },
            "transactionId": "txn-1",
        }
        error = ApprovalRequiredError.model_validate(raw)
        assert error.transaction_id == "txn-1"
        assert error.token.id == "tok-1"
