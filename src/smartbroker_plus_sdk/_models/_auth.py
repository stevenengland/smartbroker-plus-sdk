"""Pydantic models for authentication: OAuth2 tokens and 2FA tokens."""

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class TokenResponse(BaseModel):
    """OAuth2 token endpoint response.

    Represents the JSON response from the OpenID Connect
    token endpoint after a successful authorization code
    exchange or token refresh.
    """

    access_token: str
    refresh_token: str
    expires_in: int
    token_type: str


class TokenStatus(str, Enum):
    """Status of a 2FA token from the token-service."""

    APPROVED = "APPROVED"
    PENDING = "PENDING"
    INVALIDATED = "INVALIDATED"
    GRACE_PERIOD = "GRACE_PERIOD"


class TokenStatusEnvelope(BaseModel):
    """The status-poll body, so the field is validated rather than indexed.

    Reading ``body["status"]`` and calling ``TokenStatus`` on the result
    leaks a ``KeyError`` for a missing field and a ``ValueError`` for an
    unrecognised one. Naming the shape lets the existing deserializer
    answer both, with no error-handling path of its own to read.

    Deliberately unexported: it describes a wire shape callers never
    hold.
    """

    status: TokenStatus


class Token(BaseModel):
    """2FA token from the token-service API.

    Args:
        id: Token identifier (UUID).
        profile_id: Profile the token belongs to.
        device_id: Device the token is bound to.
        status: Current token status.
        iat: Issued-at timestamp in epoch seconds.
        exp: Expires-at timestamp in epoch seconds.
    """

    id: Optional[str] = None
    profile_id: Optional[str] = Field(default=None, alias="profileId")
    device_id: Optional[str] = Field(default=None, alias="deviceId")
    status: Optional[TokenStatus] = None
    iat: int
    exp: int

    model_config = {"populate_by_name": True}


class ApprovalRequiredError(BaseModel):
    """Response body for HTTP 418 when device-bound token creation requires approval.

    Args:
        token: The created token (status PENDING).
        transaction_id: Transaction to approve before token becomes usable.
    """

    token: Token
    transaction_id: Optional[str] = Field(default=None, alias="transactionId")

    model_config = {"populate_by_name": True}
