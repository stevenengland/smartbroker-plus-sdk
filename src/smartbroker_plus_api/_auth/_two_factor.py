"""2FA token lifecycle management for the Smartbroker+ token-service.

Provides sync and async clients for creating, polling, refreshing, and
invalidating 2FA tokens.  The ``acquire_approved_token`` method implements
the transparent flow: create token -> poll until APPROVED -> return token ID.
"""

import asyncio
import logging
import time
from typing import Optional, Union

from smartbroker_plus_api._error_mapping import exception_for_response
from smartbroker_plus_api._exceptions import (
    NotFoundError,
    TwoFactorError,
)
from smartbroker_plus_api._models._auth import ApprovalRequiredError, Token, TokenStatus
from smartbroker_plus_api._resources._validation import validate_path_segment
from smartbroker_plus_api._transport._urls import absolute_url
from smartbroker_plus_api._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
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
_HTTP_GET = "GET"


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
        http: HttpTransport (with NoAuthPolicy) for making requests.
        token_service_base: Base URL path for the token-service API.
        base_url: Full base URL of the API (used for absolute URL building).
    """

    def __init__(
        self,
        http: HttpTransport,
        token_service_base: str,
        base_url: str = "",
    ) -> None:
        super().__init__(token_service_base)
        self._http = http
        self._base_url = base_url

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
        response = self._http.request_raw(
            "POST",
            self._token_url(),
            headers=self._headers(bearer_token, device_id),
        )
        if response.status_code == _APPROVAL_REQUIRED_STATUS:
            return ApprovalRequiredError.model_validate(response.json())
        if response.is_error:
            raise exception_for_response(response)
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
        response = self._http.request_raw(
            _HTTP_GET,
            self._status_url(token_id),
            headers=self._headers(bearer_token),
        )
        if response.is_error:
            raise exception_for_response(response)
        return TokenStatus(response.json()["status"])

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
        response = self._http.request_raw(
            "PATCH",
            self._token_id_url(token_id),
            headers=self._headers(bearer_token, device_id),
        )
        if response.is_error:
            raise exception_for_response(response)
        return Token.model_validate(response.json())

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
        response = self._http.request_raw(
            "DELETE",
            self._token_id_url(token_id),
            headers=self._headers(bearer_token),
        )
        if response.is_error:
            raise exception_for_response(response)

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
        url = absolute_url(self._base_url, f"{self._base}/{token_id}")
        try:
            return self._http.request(
                _HTTP_GET,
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
        response = self._http.request_raw(_HTTP_GET, url, headers=headers)
        if response.status_code == _HTTP_OK:
            return True
        if response.status_code == _HTTP_UNAUTHORIZED:
            return False
        raise exception_for_response(response)


class AsyncTwoFactorClient(_TokenServiceBase):
    """Async client for the 2FA token-service.

    Args:
        http: AsyncHttpTransport (with NoAuthPolicy) for making requests.
        token_service_base: Base URL path for the token-service API.
        base_url: Full base URL of the API (used for absolute URL building).
    """

    def __init__(
        self,
        http: AsyncHttpTransport,
        token_service_base: str,
        base_url: str = "",
    ) -> None:
        super().__init__(token_service_base)
        self._http = http
        self._base_url = base_url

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
        resp = await self._http.request_raw(
            "POST",
            self._token_url(),
            headers=self._headers(bearer_token, device_id),
        )
        if resp.status_code == _APPROVAL_REQUIRED_STATUS:
            return ApprovalRequiredError.model_validate(resp.json())
        if resp.is_error:
            raise exception_for_response(resp)
        return Token.model_validate(resp.json())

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
        resp = await self._http.request_raw(
            _HTTP_GET,
            self._status_url(token_id),
            headers=self._headers(bearer_token),
        )
        if resp.is_error:
            raise exception_for_response(resp)
        return TokenStatus(resp.json()["status"])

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
        resp = await self._http.request_raw(
            "PATCH",
            self._token_id_url(token_id),
            headers=self._headers(bearer_token, device_id),
        )
        if resp.is_error:
            raise exception_for_response(resp)
        return Token.model_validate(resp.json())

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
        resp = await self._http.request_raw(
            "DELETE",
            self._token_id_url(token_id),
            headers=self._headers(bearer_token),
        )
        if resp.is_error:
            raise exception_for_response(resp)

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
        url = absolute_url(self._base_url, f"{self._base}/{token_id}")
        try:
            return await self._http.request(
                _HTTP_GET,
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
        resp = await self._http.request_raw(_HTTP_GET, url, headers=headers)
        if resp.status_code == _HTTP_OK:
            return True
        if resp.status_code == _HTTP_UNAUTHORIZED:
            return False
        raise exception_for_response(resp)
