"""OAuth2 Authorization Code + PKCE authentication flow.

Manages token exchange, refresh, and logout against an OpenID Connect
token endpoint.  Token state is held in memory.  PKCE code verifier
and challenge generation follows RFC 7636 (S256).
"""

import base64
import hashlib
import logging
import secrets
import time
from typing import Optional

import httpx

from smartbroker_plus_sdk._exceptions import (
    AuthenticationError,
    SessionInvalidCause,
    SessionInvalidError,
)
from smartbroker_plus_sdk._models._auth import TokenResponse

logger = logging.getLogger(__name__)

_VERIFIER_BYTE_LENGTH = 32
_BEARER_SAFETY_MARGIN_SECS = 60


def is_bearer_stale(token_expires_at: Optional[float]) -> bool:
    """Whether the bearer is within (or past) the 60-second safety margin.

    Pure time arithmetic — no I/O, no async — so the same helper backs
    both ``OAuthClient.bearer_is_stale`` and its async counterpart.

    Args:
        token_expires_at: Monotonic deadline at which the token expires,
            or ``None`` if no token is held.

    Returns:
        ``True`` when the token is missing or within the safety margin.
    """
    if token_expires_at is None:
        return True
    return time.monotonic() >= token_expires_at - _BEARER_SAFETY_MARGIN_SECS


_KEY_GRANT_TYPE = "grant_type"
_KEY_CLIENT_ID = "client_id"
_KEY_CLIENT_SECRET = "client_secret"
_KEY_REFRESH_TOKEN = "refresh_token"


def generate_code_verifier() -> str:
    """Generate a PKCE code verifier per RFC 7636.

    Returns:
        A URL-safe random string suitable for use as a code_verifier.
    """
    return secrets.token_urlsafe(_VERIFIER_BYTE_LENGTH)


def generate_code_challenge(code_verifier: str) -> str:
    """Generate a PKCE S256 code challenge per RFC 7636.

    Args:
        code_verifier: The code verifier to hash.

    Returns:
        Base64url-encoded SHA-256 hash of the verifier without padding.
    """
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def build_authorize_url(
    auth_base: str,
    client_id: str,
    redirect_uri: str,
    code_challenge: str,
    state: str,
) -> str:
    """Build an OAuth2 Authorization Code + PKCE authorize URL.

    Args:
        auth_base: Realm base URL (without the ``/protocol/...`` suffix).
        client_id: OAuth2 client identifier.
        redirect_uri: Redirect URI registered with the authorization server.
        code_challenge: PKCE S256 code challenge (see
            :func:`generate_code_challenge`).
        state: Anti-CSRF nonce echoed back on the callback.

    Returns:
        Fully composed ``GET`` URL ready to open in a browser.
    """
    return (
        f"{auth_base}/protocol/openid-connect/auth"
        f"?response_type=code"
        f"&client_id={client_id}"
        f"&redirect_uri={redirect_uri}"
        f"&code_challenge={code_challenge}"
        f"&code_challenge_method=S256"
        f"&state={state}"
        f"&scope=openid"
    )


def _raise_for_oauth_error(response: httpx.Response) -> None:
    """Translate an OAuth error response into an AuthenticationError."""
    try:
        error_body = response.json()
    except ValueError:
        error_body = {}
    if not isinstance(error_body, dict):
        error_body = {}
    error = error_body.get("error", "")
    description = error_body.get("error_description", "")
    parts = [part for part in (error, description) if part]
    message = ": ".join(parts) if parts else f"HTTP {response.status_code}"
    if error == "invalid_grant":
        # SessionInvalidCause.REFRESH_JWT_EXPIRED is reserved on the enum
        # but not matched here: Keycloak's wire phrasing for an aged-out
        # refresh JWT has not been observed in our sandbox. See PRD #434.
        if description == "Session not active":
            cause = SessionInvalidCause.SERVER_SESSION_REVOKED
        else:
            cause = SessionInvalidCause.UNKNOWN
        raise SessionInvalidError(message, cause=cause)
    raise AuthenticationError(message)


def _parse_token_response(response: httpx.Response) -> TokenResponse:
    """Parse a token endpoint response or raise on error."""
    if response.is_error:
        _raise_for_oauth_error(response)
    return TokenResponse.model_validate(response.json())


def _build_exchange_form(
    client_id: str,
    client_secret: str,
    code: str,
    redirect_uri: str,
    code_verifier: str,
) -> dict[str, str]:
    return {
        _KEY_GRANT_TYPE: "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        _KEY_CLIENT_ID: client_id,
        _KEY_CLIENT_SECRET: client_secret,
        "code_verifier": code_verifier,
    }


def _build_refresh_form(
    refresh_token: str,
    client_id: str,
    client_secret: str,
) -> dict[str, str]:
    return {
        _KEY_GRANT_TYPE: "refresh_token",
        _KEY_REFRESH_TOKEN: refresh_token,
        _KEY_CLIENT_ID: client_id,
        _KEY_CLIENT_SECRET: client_secret,
    }


def _build_logout_form(
    client_id: str,
    refresh_token: str,
) -> dict[str, str]:
    return {
        _KEY_CLIENT_ID: client_id,
        _KEY_REFRESH_TOKEN: refresh_token,
    }


class OAuthClient:  # noqa: WPS214  -- cohesive OAuth surface: token flow + session state share state via get_valid_access_token
    """Sync OAuth2 Authorization Code + PKCE client.

    Manages token exchange, refresh, and logout against an OpenID
    Connect token endpoint.  Token state is held in memory.

    Args:
        client: httpx.Client for making HTTP requests.
        token_url: Full URL of the token endpoint.
        client_id: OAuth2 client identifier.
        client_secret: OAuth2 client secret.
        logout_url: Full URL of the logout endpoint.  Derived from
            token_url when not provided.
    """

    def __init__(
        self,
        client: httpx.Client,
        token_url: str,
        client_id: str,
        client_secret: str,
        logout_url: Optional[str] = None,
    ) -> None:
        self._client = client
        self._token_url = token_url
        if logout_url is None:
            base_url = token_url.rsplit("/", 1)[0]
            self._logout_url = f"{base_url}/logout"
        else:
            self._logout_url = logout_url
        self._client_id = client_id
        self._client_secret = client_secret
        self._access_token: Optional[str] = None
        self._refresh_token: Optional[str] = None
        self._token_expires_at: Optional[float] = None

    @property
    def access_token(self) -> Optional[str]:
        """Current access token, or None if not authenticated."""
        return self._access_token

    @property
    def refresh_token(self) -> Optional[str]:
        """Current refresh token, or None if not authenticated."""
        return self._refresh_token

    @property
    def is_token_expired(self) -> bool:
        """Whether the access token is expired or absent."""
        if self._token_expires_at is None:
            return True
        return time.monotonic() >= self._token_expires_at

    def bearer_is_stale(self) -> bool:
        """Whether the bearer is within (or past) the 60-second safety margin."""
        return is_bearer_stale(self._token_expires_at)

    def get_valid_access_token(self) -> str:
        """Return a valid access token, refreshing automatically if expired.

        Returns:
            A valid access token string.

        Raises:
            AuthenticationError: If no tokens are available or refresh fails.
        """
        if self.is_token_expired:
            self.refresh_access_token()
        return self._access_token or ""

    def exchange_authorization_code(
        self,
        code: str,
        redirect_uri: str,
        code_verifier: str,
    ) -> TokenResponse:
        """Exchange an authorization code for access and refresh tokens.

        Args:
            code: The authorization code from the OAuth2 callback.
            redirect_uri: Redirect URI used in the authorization request.
            code_verifier: PKCE code verifier for S256 challenge validation.

        Returns:
            The token response from the authorization server.

        Raises:
            AuthenticationError: If the token exchange fails.
        """
        response = self._client.post(
            self._token_url,
            data=_build_exchange_form(
                self._client_id,
                self._client_secret,
                code,
                redirect_uri,
                code_verifier,
            ),
        )
        token = self._store_tokens(_parse_token_response(response))
        logger.info("OAuth code exchanged, session active")
        return token

    def refresh_access_token(self) -> TokenResponse:
        """Refresh the access token using the stored refresh token.

        Returns:
            The new token response from the authorization server.

        Raises:
            AuthenticationError: If no refresh token is stored or refresh fails.
        """
        if not self._refresh_token:
            logger.warning("Refresh attempted without refresh token")
            raise AuthenticationError("No refresh token available")
        response = self._client.post(
            self._token_url,
            data=_build_refresh_form(
                self._refresh_token,
                self._client_id,
                self._client_secret,
            ),
        )
        token = self._store_tokens(_parse_token_response(response))
        logger.info("access token refreshed (expires in %ds)", int(token.expires_in))
        return token

    def logout(self) -> None:
        """Revoke tokens and clear stored token state.

        Raises:
            AuthenticationError: If no tokens are stored or logout fails.
        """
        if not self._access_token or not self._refresh_token:
            logger.warning("Logout attempted without tokens")
            raise AuthenticationError("No tokens available for logout")
        response = self._client.post(
            self._logout_url,
            headers={"Authorization": f"Bearer {self._access_token}"},
            data=_build_logout_form(
                self._client_id,
                self._refresh_token,
            ),
        )
        if response.is_error:
            _raise_for_oauth_error(response)
        self._access_token = None
        self._refresh_token = None
        logger.info("session terminated")

    def seed_tokens(
        self,
        access_token: str,
        refresh_token: str,
        expires_in: float,
    ) -> None:
        """Seed in-memory token state from an external source (e.g. disk cache).

        Args:
            access_token: The access token string.
            refresh_token: The refresh token string.
            expires_in: Seconds until the access token expires.
        """
        self._access_token = access_token
        self._refresh_token = refresh_token
        self._token_expires_at = time.monotonic() + expires_in

    def snapshot_tokens(
        self,
    ) -> tuple[Optional[str], Optional[str], Optional[float]]:
        """Return the current in-memory token state.

        Returns:
            Tuple of (access_token, refresh_token, token_expires_at).
        """
        return (self._access_token, self._refresh_token, self._token_expires_at)

    def _store_tokens(self, token: TokenResponse) -> TokenResponse:
        """Update internal token state and return the token."""
        self._access_token = token.access_token
        self._refresh_token = token.refresh_token
        self._token_expires_at = time.monotonic() + token.expires_in
        return token


class AsyncOAuthClient:  # noqa: WPS214  -- cohesive OAuth surface: token flow + session state share state via get_valid_access_token
    """Async OAuth2 Authorization Code + PKCE client.

    Async counterpart to :class:`OAuthClient`.

    Args:
        client: httpx.AsyncClient for making HTTP requests.
        token_url: Full URL of the token endpoint.
        client_id: OAuth2 client identifier.
        client_secret: OAuth2 client secret.
        logout_url: Full URL of the logout endpoint.  Derived from
            token_url when not provided.
    """

    def __init__(
        self,
        client: httpx.AsyncClient,
        token_url: str,
        client_id: str,
        client_secret: str,
        logout_url: Optional[str] = None,
    ) -> None:
        self._client = client
        self._token_url = token_url
        if logout_url is None:
            base_url = token_url.rsplit("/", 1)[0]
            self._logout_url = f"{base_url}/logout"
        else:
            self._logout_url = logout_url
        self._client_id = client_id
        self._client_secret = client_secret
        self._access_token: Optional[str] = None
        self._refresh_token: Optional[str] = None
        self._token_expires_at: Optional[float] = None

    @property
    def access_token(self) -> Optional[str]:
        """Current access token, or None if not authenticated."""
        return self._access_token

    @property
    def refresh_token(self) -> Optional[str]:
        """Current refresh token, or None if not authenticated."""
        return self._refresh_token

    @property
    def is_token_expired(self) -> bool:
        """Whether the access token is expired or absent."""
        if self._token_expires_at is None:
            return True
        return time.monotonic() >= self._token_expires_at

    def bearer_is_stale(self) -> bool:
        """Whether the bearer is within (or past) the 60-second safety margin."""
        return is_bearer_stale(self._token_expires_at)

    async def get_valid_access_token(self) -> str:
        """Return a valid access token, refreshing automatically if expired.

        Returns:
            A valid access token string.

        Raises:
            AuthenticationError: If no tokens are available or refresh fails.
        """
        if self.is_token_expired:
            await self.refresh_access_token()
        return self._access_token or ""

    async def exchange_authorization_code(
        self,
        code: str,
        redirect_uri: str,
        code_verifier: str,
    ) -> TokenResponse:
        """Exchange an authorization code for access and refresh tokens.

        Args:
            code: The authorization code from the OAuth2 callback.
            redirect_uri: Redirect URI used in the authorization request.
            code_verifier: PKCE code verifier for S256 challenge validation.

        Returns:
            The token response from the authorization server.

        Raises:
            AuthenticationError: If the token exchange fails.
        """
        response = await self._client.post(
            self._token_url,
            data=_build_exchange_form(
                self._client_id,
                self._client_secret,
                code,
                redirect_uri,
                code_verifier,
            ),
        )
        token = self._store_tokens(_parse_token_response(response))
        logger.info("OAuth code exchanged, session active")
        return token

    async def refresh_access_token(self) -> TokenResponse:
        """Refresh the access token using the stored refresh token.

        Returns:
            The new token response from the authorization server.

        Raises:
            AuthenticationError: If no refresh token is stored or refresh fails.
        """
        if not self._refresh_token:
            logger.warning("Refresh attempted without refresh token")
            raise AuthenticationError("No refresh token available")
        response = await self._client.post(
            self._token_url,
            data=_build_refresh_form(
                self._refresh_token,
                self._client_id,
                self._client_secret,
            ),
        )
        token = self._store_tokens(_parse_token_response(response))
        logger.info("access token refreshed (expires in %ds)", int(token.expires_in))
        return token

    async def logout(self) -> None:
        """Revoke tokens and clear stored token state.

        Raises:
            AuthenticationError: If no tokens are stored or logout fails.
        """
        if not self._access_token or not self._refresh_token:
            logger.warning("Logout attempted without tokens")
            raise AuthenticationError("No tokens available for logout")
        response = await self._client.post(
            self._logout_url,
            headers={"Authorization": f"Bearer {self._access_token}"},
            data=_build_logout_form(
                self._client_id,
                self._refresh_token,
            ),
        )
        if response.is_error:
            _raise_for_oauth_error(response)
        self._access_token = None
        self._refresh_token = None
        logger.info("session terminated")

    def seed_tokens(
        self,
        access_token: str,
        refresh_token: str,
        expires_in: float,
    ) -> None:
        """Seed in-memory token state from an external source (e.g. disk cache).

        Args:
            access_token: The access token string.
            refresh_token: The refresh token string.
            expires_in: Seconds until the access token expires.
        """
        self._access_token = access_token
        self._refresh_token = refresh_token
        self._token_expires_at = time.monotonic() + expires_in

    def snapshot_tokens(
        self,
    ) -> tuple[Optional[str], Optional[str], Optional[float]]:
        """Return the current in-memory token state.

        Returns:
            Tuple of (access_token, refresh_token, token_expires_at).
        """
        return (self._access_token, self._refresh_token, self._token_expires_at)

    def _store_tokens(self, token: TokenResponse) -> TokenResponse:
        """Update internal token state and return the token."""
        self._access_token = token.access_token
        self._refresh_token = token.refresh_token
        self._token_expires_at = time.monotonic() + token.expires_in
        return token
