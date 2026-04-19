"""2FA token lifecycle management for the Smartbroker+ token-service.

Provides sync and async clients for creating, polling, refreshing, and
invalidating 2FA tokens.  The ``acquire_approved_token`` method implements
the transparent flow: create token -> poll until APPROVED -> return token ID.
"""

import asyncio
import logging
import time
from types import MappingProxyType
from typing import Optional, Union

import httpx

from smartbroker_plus_api._exceptions import (
    AuthenticationError,
    AuthorizationError,
    NotFoundError,
    ServerError,
    SmartbrokerApiError,
    TwoFactorError,
)
from smartbroker_plus_api._models._auth import ApprovalRequiredError, Token, TokenStatus
from smartbroker_plus_api._resources._validation import validate_path_segment
from smartbroker_plus_api._transport._urls import absolute_url
from smartbroker_plus_api._transport._bearer_http_client import (
    AsyncBearerHttpClient,
    BearerHttpClient,
)

logger = logging.getLogger(__name__)

_DEFAULT_POLL_INTERVAL = 2.0
_DEFAULT_TIMEOUT = 300.0
_TERMINAL_STATUSES = frozenset((TokenStatus.INVALIDATED, TokenStatus.GRACE_PERIOD))
_AUTH_HEADER_KEY = "Authorization"
_BEARER_PREFIX = "Bearer "
_DEVICE_ID_HEADER = "X-DEVICE-ID"
_APPROVAL_REQUIRED_STATUS = 418
_HTTP_OK = 200
_HTTP_UNAUTHORIZED = 401

_SERVER_ERROR_MIN = 500
_SERVER_ERROR_MAX = 600

_STATUS_EXCEPTION_MAP = MappingProxyType(
    {
        401: AuthenticationError,
        403: AuthorizationError,
        404: NotFoundError,
    }
)


def _raise_for_status(response: httpx.Response) -> None:
    """Raise an SDK exception for non-success HTTP responses."""
    if response.is_success:
        return
    exc_class = _STATUS_EXCEPTION_MAP.get(response.status_code)
    if (
        exc_class is None
        and _SERVER_ERROR_MIN <= response.status_code < _SERVER_ERROR_MAX
    ):
        exc_class = ServerError
    if exc_class is None:
        exc_class = SmartbrokerApiError
    raise exc_class(f"HTTP {response.status_code}")


def _validated(response: httpx.Response) -> httpx.Response:
    """Validate response and return it for further processing."""
    _raise_for_status(response)
    return response


def _check_poll_preconditions(token: Token, deadline: float) -> None:
    """Raise TwoFactorError if the token has expired or the deadline passed."""
    if time.time() >= token.exp:
        raise TwoFactorError("2FA token expired before approval")
    if time.monotonic() >= deadline:
        raise TwoFactorError("2FA approval timed out")


def _check_poll_result(status: TokenStatus) -> bool:
    """Check whether polling should stop.

    Returns:
        True when the token has been approved.

    Raises:
        TwoFactorError: When the token has been rejected or invalidated.
    """
    if status == TokenStatus.APPROVED:
        return True
    if status in _TERMINAL_STATUSES:
        raise TwoFactorError("2FA token rejected")
    return False


def _validate_poll_args(poll_interval: float, timeout: float) -> None:
    """Validate polling arguments are positive."""
    if poll_interval <= 0:
        raise TwoFactorError("poll_interval must be positive")
    if timeout <= 0:
        raise TwoFactorError("timeout must be positive")


class _TokenServiceBase:
    """Shared helpers for both sync and async 2FA clients."""

    def __init__(self, token_service_base: str) -> None:
        self._base = token_service_base

    def _headers(
        self,
        bearer_token: str,
        device_id: Optional[str] = None,
    ) -> dict[str, str]:
        headers = {_AUTH_HEADER_KEY: f"{_BEARER_PREFIX}{bearer_token}"}
        if device_id is not None:
            headers[_DEVICE_ID_HEADER] = device_id
        return headers

    def _token_url(self) -> str:
        return f"{self._base}/"

    def _status_url(self, token_id: str) -> str:
        return f"{self._base}/{token_id}/status"

    def _token_id_url(self, token_id: str) -> str:
        return f"{self._base}/{token_id}"


_TWO_FA_TOKEN_HEADER = "X-2FA-TOKEN"


class TwoFactorClient(_TokenServiceBase):
    """Sync client for the 2FA token-service.

    Args:
        client: httpx.Client for making HTTP requests.
        token_service_base: Base URL path for the token-service API.
        base_url: Full base URL of the API (used for absolute URL building).
        bearer_client: Optional BearerHttpClient for new token-service methods.
    """

    def __init__(
        self,
        client: httpx.Client,
        token_service_base: str,
        base_url: str = "",
        bearer_client: Optional[BearerHttpClient] = None,
    ) -> None:
        super().__init__(token_service_base)
        self._client = client
        self._base_url = base_url
        self._bearer_client: Optional[BearerHttpClient] = bearer_client

    def create_token(
        self,
        bearer_token: str,
        device_id: Optional[str] = None,
    ) -> Union[Token, ApprovalRequiredError]:
        """Create a new 2FA token.

        Args:
            bearer_token: OAuth2 access token for authentication.
            device_id: Optional device UUID for device-bound tokens.

        Returns:
            Token on success, or ApprovalRequiredError on HTTP 418.

        Raises:
            SmartbrokerApiError: On HTTP error responses.
        """
        logger.debug("Creating 2FA token")
        response = self._client.post(
            self._token_url(),
            headers=self._headers(bearer_token, device_id),
        )
        if response.status_code == _APPROVAL_REQUIRED_STATUS:
            return ApprovalRequiredError.model_validate(response.json())
        _raise_for_status(response)
        return Token.model_validate(response.json())

    def get_token_status(
        self,
        token_id: str,
        bearer_token: str,
    ) -> TokenStatus:
        """Get the current status of a 2FA token.

        Args:
            token_id: The token identifier.
            bearer_token: OAuth2 access token for authentication.

        Returns:
            The current TokenStatus.

        Raises:
            SmartbrokerApiError: On HTTP error responses.
        """
        logger.debug("Getting 2FA token status for %s", token_id)
        response = self._client.get(
            self._status_url(token_id),
            headers=self._headers(bearer_token),
        )
        return TokenStatus(_validated(response).json()["status"])

    def refresh_token(
        self,
        token_id: str,
        bearer_token: str,
        device_id: Optional[str] = None,
    ) -> Token:
        """Refresh an approved token, creating a new one and invalidating the old.

        Args:
            token_id: The approved token identifier to refresh.
            bearer_token: OAuth2 access token for authentication.
            device_id: Optional device UUID for device-bound tokens.

        Returns:
            The newly created Token.

        Raises:
            SmartbrokerApiError: On HTTP error responses.
        """
        logger.debug("Refreshing 2FA token %s", token_id)
        response = self._client.patch(
            self._token_id_url(token_id),
            headers=self._headers(bearer_token, device_id),
        )
        return Token.model_validate(_validated(response).json())

    def invalidate_token(
        self,
        token_id: str,
        bearer_token: str,
    ) -> None:
        """Invalidate an approved token.

        Args:
            token_id: The token identifier to invalidate.
            bearer_token: OAuth2 access token for authentication.

        Raises:
            SmartbrokerApiError: On HTTP error responses.
        """
        logger.debug("Invalidating 2FA token %s", token_id)
        response = self._client.delete(
            self._token_id_url(token_id),
            headers=self._headers(bearer_token),
        )
        _raise_for_status(response)

    def acquire_approved_token(
        self,
        bearer_token: str,
        poll_interval: float = _DEFAULT_POLL_INTERVAL,
        timeout: float = _DEFAULT_TIMEOUT,
    ) -> str:
        """Create a 2FA token and poll until approved.

        Args:
            bearer_token: OAuth2 access token for authentication.
            poll_interval: Seconds between status polls.
            timeout: Maximum seconds to wait for approval.

        Returns:
            The approved token ID.

        Raises:
            TwoFactorError: On rejection, token expiry, timeout,
                missing token ID, or invalid arguments.
        """
        _validate_poll_args(poll_interval, timeout)
        create_response = self.create_token(bearer_token)
        if isinstance(create_response, ApprovalRequiredError):
            raise TwoFactorError("Device-bound token requires approval")
        token = create_response
        if not token.id:
            raise TwoFactorError("Token service returned no token ID")
        token_id = token.id
        deadline = time.monotonic() + timeout
        while True:
            _check_poll_preconditions(token, deadline)
            status = self.get_token_status(token_id, bearer_token)
            logger.debug("Polling 2FA token %s, status=%s", token_id, status.value)
            if _check_poll_result(status):
                return token_id
            time.sleep(poll_interval)

    def get_token(
        self,
        token_id: str,
        bearer_token: str,
    ) -> Optional[Token]:
        """Retrieve an existing 2FA token by ID.

        Args:
            token_id: The token UUID to retrieve.
            bearer_token: OAuth2 access token for authentication.

        Returns:
            The Token if found, or None on 404.

        Raises:
            SmartbrokerApiError: On non-404 HTTP error responses.
        """
        validate_path_segment(token_id, "token_id")
        if self._bearer_client is None:
            raise ValueError("bearer_client is required for get_token")
        url = absolute_url(self._base_url, f"{self._base}/{token_id}")
        try:
            return self._bearer_client.request(
                "GET",
                url,
                response_model=Token,
                headers=self._headers(bearer_token),
            )
        except NotFoundError:
            return None

    def is_token_valid(
        self,
        two_factor_token: str,
        bearer_token: str,
    ) -> bool:
        """Check whether a 2FA token is currently valid (status APPROVED).

        Sends the 2FA token as an ``X-2FA-TOKEN`` header.

        Args:
            two_factor_token: The 2FA token UUID to validate.
            bearer_token: OAuth2 access token for authentication.

        Returns:
            True if the token is APPROVED (HTTP 200), False if not (HTTP 401).

        Raises:
            SmartbrokerApiError: On any status other than 200 or 401.
        """
        url = absolute_url(self._base_url, f"{self._base}/token-info")
        headers = {
            **self._headers(bearer_token),
            _TWO_FA_TOKEN_HEADER: two_factor_token,
        }
        response = self._client.get(url, headers=headers)
        if response.status_code == _HTTP_OK:
            return True
        if response.status_code == _HTTP_UNAUTHORIZED:
            return False
        _raise_for_status(response)
        return False


class AsyncTwoFactorClient(_TokenServiceBase):
    """Async client for the 2FA token-service.

    Args:
        client: httpx.AsyncClient for making HTTP requests.
        token_service_base: Base URL path for the token-service API.
        base_url: Full base URL of the API (used for absolute URL building).
        bearer_client: Optional AsyncBearerHttpClient for new token-service methods.
    """

    def __init__(
        self,
        client: httpx.AsyncClient,
        token_service_base: str,
        base_url: str = "",
        bearer_client: Optional[AsyncBearerHttpClient] = None,
    ) -> None:
        super().__init__(token_service_base)
        self._client = client
        self._base_url = base_url
        self._bearer_client: Optional[AsyncBearerHttpClient] = bearer_client

    async def create_token(
        self,
        bearer_token: str,
        device_id: Optional[str] = None,
    ) -> Union[Token, ApprovalRequiredError]:
        """Create a new 2FA token.

        Args:
            bearer_token: OAuth2 access token for authentication.
            device_id: Optional device UUID for device-bound tokens.

        Returns:
            Token on success, or ApprovalRequiredError on HTTP 418.

        Raises:
            SmartbrokerApiError: On HTTP error responses.
        """
        logger.debug("Creating 2FA token")
        response = await self._client.post(
            self._token_url(),
            headers=self._headers(bearer_token, device_id),
        )
        if response.status_code == _APPROVAL_REQUIRED_STATUS:
            return ApprovalRequiredError.model_validate(response.json())
        _raise_for_status(response)
        return Token.model_validate(response.json())

    async def get_token_status(
        self,
        token_id: str,
        bearer_token: str,
    ) -> TokenStatus:
        """Get the current status of a 2FA token.

        Args:
            token_id: The token identifier.
            bearer_token: OAuth2 access token for authentication.

        Returns:
            The current TokenStatus.

        Raises:
            SmartbrokerApiError: On HTTP error responses.
        """
        logger.debug("Getting 2FA token status for %s", token_id)
        response = await self._client.get(
            self._status_url(token_id),
            headers=self._headers(bearer_token),
        )
        return TokenStatus(_validated(response).json()["status"])

    async def refresh_token(
        self,
        token_id: str,
        bearer_token: str,
        device_id: Optional[str] = None,
    ) -> Token:
        """Refresh an approved token, creating a new one and invalidating the old.

        Args:
            token_id: The approved token identifier to refresh.
            bearer_token: OAuth2 access token for authentication.
            device_id: Optional device UUID for device-bound tokens.

        Returns:
            The newly created Token.

        Raises:
            SmartbrokerApiError: On HTTP error responses.
        """
        logger.debug("Refreshing 2FA token %s", token_id)
        response = await self._client.patch(
            self._token_id_url(token_id),
            headers=self._headers(bearer_token, device_id),
        )
        return Token.model_validate(_validated(response).json())

    async def invalidate_token(
        self,
        token_id: str,
        bearer_token: str,
    ) -> None:
        """Invalidate an approved token.

        Args:
            token_id: The token identifier to invalidate.
            bearer_token: OAuth2 access token for authentication.

        Raises:
            SmartbrokerApiError: On HTTP error responses.
        """
        logger.debug("Invalidating 2FA token %s", token_id)
        response = await self._client.delete(
            self._token_id_url(token_id),
            headers=self._headers(bearer_token),
        )
        _raise_for_status(response)

    async def acquire_approved_token(
        self,
        bearer_token: str,
        poll_interval: float = _DEFAULT_POLL_INTERVAL,
        timeout: float = _DEFAULT_TIMEOUT,
    ) -> str:
        """Create a 2FA token and poll until approved.

        Args:
            bearer_token: OAuth2 access token for authentication.
            poll_interval: Seconds between status polls.
            timeout: Maximum seconds to wait for approval.

        Returns:
            The approved token ID.

        Raises:
            TwoFactorError: On rejection, token expiry, timeout,
                missing token ID, or invalid arguments.
        """
        _validate_poll_args(poll_interval, timeout)
        create_response = await self.create_token(bearer_token)
        if isinstance(create_response, ApprovalRequiredError):
            raise TwoFactorError("Device-bound token requires approval")
        token = create_response
        if not token.id:
            raise TwoFactorError("Token service returned no token ID")
        token_id = token.id
        deadline = time.monotonic() + timeout
        while True:
            _check_poll_preconditions(token, deadline)
            status = await self.get_token_status(token_id, bearer_token)
            logger.debug("Polling 2FA token %s, status=%s", token_id, status.value)
            if _check_poll_result(status):
                return token_id
            await asyncio.sleep(poll_interval)

    async def get_token(
        self,
        token_id: str,
        bearer_token: str,
    ) -> Optional[Token]:
        """Retrieve an existing 2FA token by ID.

        Args:
            token_id: The token UUID to retrieve.
            bearer_token: OAuth2 access token for authentication.

        Returns:
            The Token if found, or None on 404.

        Raises:
            SmartbrokerApiError: On non-404 HTTP error responses.
        """
        validate_path_segment(token_id, "token_id")
        if self._bearer_client is None:
            raise ValueError("bearer_client is required for get_token")
        url = absolute_url(self._base_url, f"{self._base}/{token_id}")
        try:
            return await self._bearer_client.request(
                "GET",
                url,
                response_model=Token,
                headers=self._headers(bearer_token),
            )
        except NotFoundError:
            return None

    async def is_token_valid(
        self,
        two_factor_token: str,
        bearer_token: str,
    ) -> bool:
        """Check whether a 2FA token is currently valid (status APPROVED).

        Sends the 2FA token as an ``X-2FA-TOKEN`` header.

        Args:
            two_factor_token: The 2FA token UUID to validate.
            bearer_token: OAuth2 access token for authentication.

        Returns:
            True if the token is APPROVED (HTTP 200), False if not (HTTP 401).

        Raises:
            SmartbrokerApiError: On any status other than 200 or 401.
        """
        url = absolute_url(self._base_url, f"{self._base}/token-info")
        headers = {
            **self._headers(bearer_token),
            _TWO_FA_TOKEN_HEADER: two_factor_token,
        }
        response = await self._client.get(url, headers=headers)
        if response.status_code == _HTTP_OK:
            return True
        if response.status_code == _HTTP_UNAUTHORIZED:
            return False
        _raise_for_status(response)
        return False
