"""Pydantic models for OAuth2 token responses."""

from pydantic import BaseModel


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
