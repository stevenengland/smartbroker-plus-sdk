"""Sync-pure request helpers for the OAuth2 Authorization Code + PKCE flow.

All functions are pure over inputs apart from a warning log: no I/O, no httpx, no await.

OAuth posts ``application/x-www-form-urlencoded`` bodies to absolute
token/logout URLs via the raw httpx client, bypassing the
``ResourceRequest`` / ``_http`` transport. The helpers therefore return an
auth-local :class:`OAuthFormRequest` rather than a ``ResourceRequest``
(see ADR / decisions.md D1).
"""

import logging
from dataclasses import dataclass
from typing import Optional

from smartbroker_plus_sdk._exceptions import AuthenticationError

logger = logging.getLogger(__name__)

_KEY_GRANT_TYPE = "grant_type"
_KEY_CLIENT_ID = "client_id"
_KEY_CLIENT_SECRET = "client_secret"
_KEY_REFRESH_TOKEN = "refresh_token"


@dataclass(frozen=True)
class OAuthFormRequest:
    """Describes a form-encoded OAuth POST built by a helper.

    Attributes:
        form: The ``application/x-www-form-urlencoded`` body fields.
    """

    form: dict[str, str]


def build_exchange_form(
    client_id: str,
    client_secret: str,
    code: str,
    redirect_uri: str,
    code_verifier: str,
) -> dict[str, str]:
    """Build the form body for the authorization_code grant."""
    return {
        _KEY_GRANT_TYPE: "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        _KEY_CLIENT_ID: client_id,
        _KEY_CLIENT_SECRET: client_secret,
        "code_verifier": code_verifier,
    }


def build_refresh_form(
    refresh_token: str,
    client_id: str,
    client_secret: str,
) -> dict[str, str]:
    """Build the form body for the refresh_token grant."""
    return {
        _KEY_GRANT_TYPE: "refresh_token",
        _KEY_REFRESH_TOKEN: refresh_token,
        _KEY_CLIENT_ID: client_id,
        _KEY_CLIENT_SECRET: client_secret,
    }


def build_logout_form(
    client_id: str,
    client_secret: str,
    refresh_token: str,
) -> dict[str, str]:
    """Build the form body that ends the session at the logout endpoint.

    The client authenticates itself the way the token and refresh requests
    do; a confidential client's logout is rejected without its secret.
    """
    return {
        _KEY_CLIENT_ID: client_id,
        _KEY_CLIENT_SECRET: client_secret,
        _KEY_REFRESH_TOKEN: refresh_token,
    }


def prepare_exchange(
    client_id: str,
    client_secret: str,
    code: str,
    redirect_uri: str,
    code_verifier: str,
) -> OAuthFormRequest:
    """Shape the authorization_code exchange POST (no pre-call guard)."""
    return OAuthFormRequest(
        form=build_exchange_form(
            client_id, client_secret, code, redirect_uri, code_verifier
        ),
    )


def prepare_refresh(
    refresh_token: Optional[str],
    client_id: str,
    client_secret: str,
) -> OAuthFormRequest:
    """Shape the refresh POST, guarding on a stored refresh token.

    Raises:
        AuthenticationError: If no refresh token is stored.
    """
    if not refresh_token:
        logger.warning("Refresh attempted without refresh token")
        raise AuthenticationError("No refresh token available")
    return OAuthFormRequest(
        form=build_refresh_form(refresh_token, client_id, client_secret),
    )


def prepare_logout(
    client_id: str,
    client_secret: str,
    refresh_token: Optional[str],
) -> OAuthFormRequest:
    """Shape the logout POST, guarding on a stored refresh token.

    No access token is needed: the refresh token names the session and the
    client secret authenticates the caller, so an expired bearer still logs
    out.

    Raises:
        AuthenticationError: If no refresh token is stored.
    """
    if not refresh_token:
        logger.warning("Logout attempted without tokens")
        raise AuthenticationError("No tokens available for logout")
    return OAuthFormRequest(
        form=build_logout_form(client_id, client_secret, refresh_token),
    )
