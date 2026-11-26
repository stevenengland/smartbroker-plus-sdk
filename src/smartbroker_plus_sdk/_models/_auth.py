"""Pydantic model for the OAuth2 token endpoint response."""

from typing import Optional

from pydantic import BaseModel


class TokenResponse(BaseModel):
    """OAuth2 token endpoint response.

    Represents the JSON response from the OpenID Connect
    token endpoint after a successful authorization code
    exchange or token refresh. ``refresh_expires_in`` is the time left
    until the session ends; absent or ``0`` means the server did not say.
    """

    access_token: str
    refresh_token: str
    expires_in: int
    token_type: str
    refresh_expires_in: Optional[int] = None
