"""Sync-pure request helpers for the 2FA token-service.

All functions are pure over inputs apart from a debug log: no I/O, no httpx, no await.
"""

import logging
from typing import Optional

from smartbroker_plus_sdk._models._auth import Token, TokenStatus
from smartbroker_plus_sdk._resources._request import ResourceRequest
from smartbroker_plus_sdk._resources._validation import validate_path_segment
from smartbroker_plus_sdk._transport._urls import absolute_url

logger = logging.getLogger(__name__)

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


def prepare_create_token(
    base: str,
    bearer_token: str,
    device_id: Optional[str] = None,
) -> tuple[ResourceRequest, type[Token]]:
    """Prepare the ``two_factor.create_token`` request and response model."""
    logger.debug("Creating 2FA token")
    return build_create_token_request(base, bearer_token, device_id), Token


def prepare_get_token_status(
    base: str,
    token_id: str,
    bearer_token: str,
) -> tuple[ResourceRequest, type[TokenStatus]]:
    """Prepare the ``two_factor.get_token_status`` request and response model."""
    logger.debug("Getting 2FA token status for %s", token_id)
    return build_get_token_status_request(base, token_id, bearer_token), TokenStatus


def prepare_refresh_token(
    base: str,
    token_id: str,
    bearer_token: str,
    device_id: Optional[str] = None,
) -> tuple[ResourceRequest, type[Token]]:
    """Prepare the ``two_factor.refresh_token`` request and response model."""
    logger.debug("Refreshing 2FA token %s", token_id)
    return build_refresh_token_request(base, token_id, bearer_token, device_id), Token


def prepare_invalidate_token(
    base: str,
    token_id: str,
    bearer_token: str,
) -> tuple[ResourceRequest, None]:
    """Prepare the ``two_factor.invalidate_token`` request (void — no model)."""
    logger.debug("Invalidating 2FA token %s", token_id)
    return build_invalidate_token_request(base, token_id, bearer_token), None


def prepare_get_token(
    base: str,
    base_url: str,
    token_id: str,
    bearer_token: str,
) -> tuple[ResourceRequest, type[Token]]:
    """Prepare the ``two_factor.get_token`` request and response model."""
    return build_get_token_request(base, base_url, token_id, bearer_token), Token


def prepare_is_token_valid(
    base: str,
    base_url: str,
    two_factor_token: str,
    bearer_token: str,
) -> tuple[ResourceRequest, None]:
    """Prepare the ``two_factor.is_token_valid`` request (void — no model)."""
    return (
        build_is_token_valid_request(base, base_url, two_factor_token, bearer_token),
        None,
    )
