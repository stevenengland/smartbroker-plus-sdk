"""2FA token lifecycle management for the Smartbroker+ token-service.

Provides sync and async clients for creating, polling, refreshing, and
invalidating 2FA tokens.  The ``acquire_approved_token`` method implements
the transparent flow: create token -> poll until APPROVED -> return token ID.
"""

import asyncio
import logging
import time
from typing import Optional, Union

import httpx

from smartbroker_plus_sdk._auth._two_factor_poll import (
    Return,
    Sleep,
    poll_flow,
    validate_poll_args,
)
from smartbroker_plus_sdk._auth._two_factor_requests import (
    build_create_token_request,
    build_get_token_request,
    build_get_token_status_request,
    build_invalidate_token_request,
    build_is_token_valid_request,
    build_refresh_token_request,
)
from smartbroker_plus_sdk._error_mapping import exception_for_response
from smartbroker_plus_sdk._exceptions import (
    NotFoundError,
    TwoFactorError,
    TwoFactorTokenExpiredError,
)
from smartbroker_plus_sdk._models._auth import ApprovalRequiredError, Token, TokenStatus
from smartbroker_plus_sdk._resources._request import ResourceRequest
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)

logger = logging.getLogger(__name__)

_DEFAULT_POLL_INTERVAL = 2.0
_DEFAULT_TIMEOUT = 300.0
_APPROVAL_REQUIRED_STATUS = 418
_HTTP_OK = 200
_HTTP_UNAUTHORIZED = 401


def _dict_headers(req: ResourceRequest) -> Optional[dict[str, str]]:
    return dict(req.headers) if req.headers else None


class TwoFactorClient:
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
        self._http = http
        self._base = token_service_base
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
        response = self._raw(
            build_create_token_request(self._base, bearer_token, device_id)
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
        response = self._raw(
            build_get_token_status_request(self._base, token_id, bearer_token)
        )
        if response.status_code == _HTTP_UNAUTHORIZED:
            raise TwoFactorTokenExpiredError("2FA token expired (401 on status poll)")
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
        response = self._raw(
            build_refresh_token_request(self._base, token_id, bearer_token, device_id)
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
        response = self._raw(
            build_invalidate_token_request(self._base, token_id, bearer_token)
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
        validate_poll_args(poll_interval, timeout)
        create_response = self.create_token(bearer_token)
        if isinstance(create_response, ApprovalRequiredError):
            raise TwoFactorError("Device-bound token requires approval")
        gen = poll_flow(create_response, poll_interval, timeout)
        action = next(gen)
        while not isinstance(action, Return):
            if isinstance(action, Sleep):
                time.sleep(action.delay)
                action = gen.send(None)
            else:
                action = gen.send(self.get_token_status(action.token_id, bearer_token))
        return action.token_id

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
        req = build_get_token_request(
            self._base, self._base_url, token_id, bearer_token
        )
        try:
            return self._http.request(
                req.method,
                req.path,
                response_model=Token,
                headers=_dict_headers(req),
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
        response = self._raw(
            build_is_token_valid_request(
                self._base, self._base_url, two_factor_token, bearer_token
            )
        )
        if response.status_code == _HTTP_OK:
            return True
        if response.status_code == _HTTP_UNAUTHORIZED:
            return False
        raise exception_for_response(response)

    def _raw(self, req: ResourceRequest) -> httpx.Response:
        return self._http.request_raw(req.method, req.path, headers=_dict_headers(req))


class AsyncTwoFactorClient:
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
        self._http = http
        self._base = token_service_base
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
        resp = await self._araw(
            build_create_token_request(self._base, bearer_token, device_id)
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
        resp = await self._araw(
            build_get_token_status_request(self._base, token_id, bearer_token)
        )
        if resp.status_code == _HTTP_UNAUTHORIZED:
            raise TwoFactorTokenExpiredError("2FA token expired (401 on status poll)")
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
        resp = await self._araw(
            build_refresh_token_request(self._base, token_id, bearer_token, device_id)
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
        resp = await self._araw(
            build_invalidate_token_request(self._base, token_id, bearer_token)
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
        validate_poll_args(poll_interval, timeout)
        create_response = await self.create_token(bearer_token)
        if isinstance(create_response, ApprovalRequiredError):
            raise TwoFactorError("Device-bound token requires approval")
        gen = poll_flow(create_response, poll_interval, timeout)
        action = next(gen)
        while not isinstance(action, Return):
            if isinstance(action, Sleep):
                await asyncio.sleep(action.delay)
                action = gen.send(None)
            else:
                action = gen.send(
                    await self.get_token_status(action.token_id, bearer_token)
                )
        return action.token_id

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
        req = build_get_token_request(
            self._base, self._base_url, token_id, bearer_token
        )
        try:
            return await self._http.request(
                req.method,
                req.path,
                response_model=Token,
                headers=_dict_headers(req),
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
        resp = await self._araw(
            build_is_token_valid_request(
                self._base, self._base_url, two_factor_token, bearer_token
            )
        )
        if resp.status_code == _HTTP_OK:
            return True
        if resp.status_code == _HTTP_UNAUTHORIZED:
            return False
        raise exception_for_response(resp)

    async def _araw(self, req: ResourceRequest) -> httpx.Response:
        return await self._http.request_raw(
            req.method, req.path, headers=_dict_headers(req)
        )
