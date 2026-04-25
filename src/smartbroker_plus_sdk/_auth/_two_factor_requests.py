"""Sync-pure request helpers for the 2FA token-service.

All functions are pure: no I/O, no httpx, no side effects.
"""

from typing import Optional

from smartbroker_plus_sdk._resources._request import ResourceRequest
from smartbroker_plus_sdk._resources._validation import validate_path_segment
from smartbroker_plus_sdk._transport._urls import absolute_url

_AUTH_HEADER_KEY = "Authorization"
_BEARER_PREFIX = "Bearer "
_DEVICE_ID_HEADER = "X-DEVICE-ID"
_TWO_FA_TOKEN_HEADER = "X-2FA-TOKEN"


def _auth_headers(
    bearer_token: str,
    device_id: Optional[str] = None,
) -> dict[str, str]:
    headers: dict[str, str] = {_AUTH_HEADER_KEY: f"{_BEARER_PREFIX}{bearer_token}"}
    if device_id is not None:
        headers[_DEVICE_ID_HEADER] = device_id
    return headers


def build_create_token_request(
    base: str,
    bearer_token: str,
    device_id: Optional[str] = None,
) -> ResourceRequest:
    """Describe ``POST {base}/`` — create a 2FA token."""
    return ResourceRequest(
        method="POST",
        path=f"{base}/",
        headers=_auth_headers(bearer_token, device_id),
    )


def build_get_token_status_request(
    base: str,
    token_id: str,
    bearer_token: str,
) -> ResourceRequest:
    """Describe ``GET {base}/{token_id}/status`` — poll token status."""
    return ResourceRequest(
        method="GET",
        path=f"{base}/{token_id}/status",
        headers=_auth_headers(bearer_token),
    )


def build_refresh_token_request(
    base: str,
    token_id: str,
    bearer_token: str,
    device_id: Optional[str] = None,
) -> ResourceRequest:
    """Describe ``PATCH {base}/{token_id}`` — refresh an approved token."""
    return ResourceRequest(
        method="PATCH",
        path=f"{base}/{token_id}",
        headers=_auth_headers(bearer_token, device_id),
    )


def build_invalidate_token_request(
    base: str,
    token_id: str,
    bearer_token: str,
) -> ResourceRequest:
    """Describe ``DELETE {base}/{token_id}`` — invalidate a token."""
    return ResourceRequest(
        method="DELETE",
        path=f"{base}/{token_id}",
        headers=_auth_headers(bearer_token),
    )


def build_get_token_request(
    base: str,
    base_url: str,
    token_id: str,
    bearer_token: str,
) -> ResourceRequest:
    """Describe ``GET {base}/{token_id}`` — retrieve a token by ID.

    Args:
        base: Token-service base path.
        base_url: Full API base URL for absolute URL construction.
        token_id: Token UUID to fetch.
        bearer_token: OAuth2 access token.

    Raises:
        ValueError: If token_id is an unsafe path segment.
    """
    validate_path_segment(token_id, "token_id")
    url = absolute_url(base_url, f"{base}/{token_id}")
    return ResourceRequest(
        method="GET",
        path=url,
        headers=_auth_headers(bearer_token),
    )


def build_is_token_valid_request(
    base: str,
    base_url: str,
    two_factor_token: str,
    bearer_token: str,
) -> ResourceRequest:
    """Describe ``GET {base}/token-info`` — check 2FA token validity."""
    url = absolute_url(base_url, f"{base}/token-info")
    return ResourceRequest(
        method="GET",
        path=url,
        headers={**_auth_headers(bearer_token), _TWO_FA_TOKEN_HEADER: two_factor_token},
    )
