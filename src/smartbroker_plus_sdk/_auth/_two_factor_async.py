"""2FA token lifecycle management for the Smartbroker+ token-service.

Provides the client for creating, polling, refreshing, and
invalidating 2FA tokens.  The ``acquire_approved_token`` method implements
the transparent flow: create token -> poll until APPROVED -> return token ID.
"""

import asyncio
import logging
from typing import Optional, Self, Union

import httpx

from smartbroker_plus_sdk._auth._two_factor_poll import (
    Return,
    Sleep,
    classify_create_result,
    poll_flow,
    validate_poll_args,
)
from smartbroker_plus_sdk._auth._two_factor_requests import (
    prepare_create_token,
    prepare_get_token,
    prepare_get_token_status,
    prepare_invalidate_token,
    prepare_is_token_valid,
    prepare_refresh_token,
)
from smartbroker_plus_sdk._error_mapping import exception_for_response
from smartbroker_plus_sdk._exceptions import (
    NotFoundError,
    TwoFactorTokenExpiredError,
)
from smartbroker_plus_sdk._models._auth import (
    ApprovalRequiredError,
    Token,
    TokenStatus,
    TokenStatusEnvelope,
)
from smartbroker_plus_sdk._resources._request import ResourceRequest
from smartbroker_plus_sdk._transport._http_transport import AsyncHttpTransport
from smartbroker_plus_sdk._transport._response import deserialize
from smartbroker_plus_sdk._two_factor_migration import warn_two_factor_deprecated

logger = logging.getLogger(__name__)

_DEFAULT_POLL_INTERVAL = 2.0
_DEFAULT_TIMEOUT = 300.0
_APPROVAL_REQUIRED_STATUS = 418
_HTTP_OK = 200
_HTTP_UNAUTHORIZED = 401


def _dict_headers(req: ResourceRequest) -> Optional[dict[str, str]]:
    return dict(req.headers) if req.headers else None


class AsyncTwoFactorClient:
    """Client for the 2FA token-service.

    Deprecated: the vendor is folding the second factor into the login
    flow, which retires the token-service this client speaks to. Removed
    in 1.0; constructing one emits a ``DeprecationWarning`` once the
    migration switch is off.

    Args:
        http: HTTP transport (with NoAuthPolicy) for making requests.
        token_service_base: Base URL path for the token-service API.
        base_url: Full base URL of the API (used for absolute URL building).
    """

    def __init__(
        self,
        http: AsyncHttpTransport,
        token_service_base: str,
        base_url: str = "",
    ) -> None:
        warn_two_factor_deprecated()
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
        req, _ = prepare_create_token(self._base, bearer_token, device_id)
        resp = await self._araw(req)
        if resp.status_code == _APPROVAL_REQUIRED_STATUS:
            return deserialize(resp, ApprovalRequiredError)
        if resp.is_error:
            raise exception_for_response(resp)
        return deserialize(resp, Token)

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
        req, _ = prepare_get_token_status(self._base, token_id, bearer_token)
        resp = await self._araw(req)
        if resp.status_code == _HTTP_UNAUTHORIZED:
            raise TwoFactorTokenExpiredError("2FA token expired (401 on status poll)")
        if resp.is_error:
            raise exception_for_response(resp)
        return deserialize(resp, TokenStatusEnvelope).status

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
        req, _ = prepare_refresh_token(self._base, token_id, bearer_token, device_id)
        resp = await self._araw(req)
        if resp.is_error:
            raise exception_for_response(resp)
        return deserialize(resp, Token)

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
        req, _ = prepare_invalidate_token(self._base, token_id, bearer_token)
        resp = await self._araw(req)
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
        token = classify_create_result(await self.create_token(bearer_token))
        gen = poll_flow(token, poll_interval, timeout)
        action = next(gen)
        while not isinstance(action, Return):
            if isinstance(action, Sleep):
                await asyncio.sleep(action.delay)
                action = gen.send(None)
            else:
                status = await self.get_token_status(action.token_id, bearer_token)
                action = gen.send(status)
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
        req, model = prepare_get_token(
            self._base, self._base_url, token_id, bearer_token
        )
        try:
            return await self._http.request(
                req.method,
                req.path,
                response_model=model,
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
        req, _ = prepare_is_token_valid(
            self._base, self._base_url, two_factor_token, bearer_token
        )
        resp = await self._araw(req)
        if resp.status_code == _HTTP_OK:
            return True
        if resp.status_code == _HTTP_UNAUTHORIZED:
            return False
        raise exception_for_response(resp)

    async def _araw(self, req: ResourceRequest) -> httpx.Response:
        headers = _dict_headers(req)
        return await self._http.request_raw(req.method, req.path, headers=headers)

    @classmethod
    def _for_client_wiring(
        cls,
        http: AsyncHttpTransport,
        token_service_base: str,
        base_url: str = "",
    ) -> Self:
        """Build the instance the entry-point client hangs off its property.

        The public constructor announces the removal because a consumer
        naming this class has reached for the retired feature directly.
        The SDK's own client has to build one regardless — its
        ``two_factor`` property must still return something, and that
        property does its own announcing — so this path stays quiet and a
        plain client construction gains no warning it did not have before.

        Args:
            http: HTTP transport (with NoAuthPolicy) for making requests.
            token_service_base: Base URL path for the token-service API.
            base_url: Full base URL of the API.

        Returns:
            A client wired exactly as the public constructor wires one.
        """
        instance = cls.__new__(cls)
        instance._http = http
        instance._base = token_service_base
        instance._base_url = base_url
        return instance
