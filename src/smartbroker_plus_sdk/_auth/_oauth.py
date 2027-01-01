# GENERATED FROM _oauth_async.py — DO NOT EDIT.
# Run `python tools/unasync.py` to regenerate after editing the source.
"""OAuth2 Authorization Code + PKCE authentication flow.

Manages token exchange, refresh, and logout against an OpenID Connect
token endpoint.  Token state is held in memory.  PKCE code verifier
and challenge generation follows RFC 7636 (S256).
"""

import base64
import functools
import hashlib
import logging
import secrets
import time
from types import MappingProxyType
from typing import Callable, Optional
from urllib.parse import urlencode

import httpx

from smartbroker_plus_sdk._auth._environments import AuthEndpoints
from smartbroker_plus_sdk._auth._oauth_requests import (
    prepare_exchange,
    prepare_logout,
    prepare_refresh,
)
from smartbroker_plus_sdk._auth._refresh_lock import RefreshLock
from smartbroker_plus_sdk._auth._session_expiry import (
    SESSION_RECOVERY as SESSION_RECOVERY,
)
from smartbroker_plus_sdk._auth._session_expiry import SessionExpiryTracker
from smartbroker_plus_sdk._exceptions import (
    AuthenticationError,
    SmartbrokerApiError,
    AuthorizationCodeRejectedError,
    NetworkError,
    ServerError,
    SessionInvalidCause,
    SessionInvalidError,
    bare_message,
)
from smartbroker_plus_sdk._models._auth import TokenResponse
from smartbroker_plus_sdk._response_excerpt import (
    excerpt,
    json_object,
    media_type,
)
from smartbroker_plus_sdk._transport._response import deserialize
from smartbroker_plus_sdk._transport._translation import translating

logger = logging.getLogger(__name__)

# The only method the OAuth client uses; named for the translation
# boundary, which reports the request that failed.
_POST = "POST"
_VERIFIER_BYTE_LENGTH = 32
_BEARER_SAFETY_MARGIN_SECS = 60

# Left literal in query values by the authorize-URL encoder.  RFC 3986 §3.4
# admits both in a query component, and holding them back keeps the emitted
# URL byte-identical to what the SDK's own loopback redirect URI produced
# before the query was encoded at all.  Every character that carries query
# structure -- ``?``, ``&``, ``=``, space -- is still encoded.
_QUERY_SAFE_CHARS = ":/"

# Subscriber notified when a credential pair issued by the authorization
# server becomes current: ``(access_token, refresh_token, expires_in)``,
# mirroring the arguments ``seed_tokens`` takes in the other direction.
#
# Deliberately a plain callable in both flavors rather than an awaitable one:
# ``tools/unasync.py`` cannot unwrap ``Callable[..., Awaitable[...]]``, so an
# awaitable hook would generate a sync twin annotated to return an awaitable
# it never produces.
CredentialsHook = Callable[[str, str, float], None]

_INVALID_GRANT = "invalid_grant"
_AUTHORIZATION_CODE_GRANT = "authorization_code"
_REFRESH_TOKEN_GRANT = "refresh_token"

# Keyed on the authorization server's verbatim ``error_description``.
_REFRESH_REJECTION_CAUSES = MappingProxyType(
    {
        "Token is not active": SessionInvalidCause.REFRESH_JWT_EXPIRED,
        "Session not active": SessionInvalidCause.SERVER_SESSION_REVOKED,
    }
)


def is_bearer_stale(token_expires_at: Optional[float]) -> bool:
    """Whether the bearer is within (or past) the 60-second safety margin.

    Pure time arithmetic — no I/O, no concurrency — so the same helper
    backs both ``OAuthClient.bearer_is_stale`` and its async counterpart.

    Args:
        token_expires_at: Monotonic deadline at which the token expires,
            or ``None`` if no token is held.

    Returns:
        ``True`` when the token is missing or within the safety margin.
    """
    if token_expires_at is None:
        return True
    return time.monotonic() >= token_expires_at - _BEARER_SAFETY_MARGIN_SECS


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
    endpoints: AuthEndpoints,
    *,
    client_id: str,
    redirect_uri: str,
    code_challenge: str,
    state: str,
) -> str:
    """Build an OAuth2 Authorization Code + PKCE authorize URL.

    Args:
        endpoints: The endpoints ``resolve_environment`` or
            ``resolve_custom_environment`` returned.
        client_id: OAuth2 client identifier.
        redirect_uri: Redirect URI registered with the authorization server.
        code_challenge: PKCE S256 code challenge (see
            :func:`generate_code_challenge`).
        state: Anti-CSRF nonce echoed back on the callback.

    Returns:
        Fully composed ``GET`` URL ready to open in a browser.
    """
    query = urlencode(
        {
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": redirect_uri,
            "code_challenge": code_challenge,
            "code_challenge_method": "S256",
            "state": state,
            "scope": "openid",
        },
        safe=_QUERY_SAFE_CHARS,
    )
    return f"{endpoints.auth_url}/protocol/openid-connect/auth?{query}"


def _string_field(error_body: dict[str, object], name: str) -> str:
    field_value = error_body.get(name)
    return field_value if isinstance(field_value, str) else ""


def _read_oauth_error_body(response: httpx.Response) -> tuple[str, str]:
    """Return the server's ``(error, error_description)`` pair, verbatim.

    A field that is no string counts as absent, and so does a body that
    cannot be decoded or was never read: when a response hook raises, the
    client closes the response on its way out, and the body is
    unrecoverable by the time the failure is translated.
    """
    error_body = json_object(response) or {}
    return (
        _string_field(error_body, "error"),
        _string_field(error_body, "error_description"),
    )


def _classify_refresh_rejection(description: str) -> SessionInvalidCause:
    """Classify why the authorization server refused a refresh token."""
    return _REFRESH_REJECTION_CAUSES.get(description, SessionInvalidCause.UNKNOWN)


def _oauth_error_class(
    response: httpx.Response, error: str, grant: str
) -> type[SmartbrokerApiError]:
    """The member for every error response but a dead session."""
    if error == _INVALID_GRANT and grant == _AUTHORIZATION_CODE_GRANT:
        return AuthorizationCodeRejectedError
    if response.is_server_error:
        return ServerError
    return AuthenticationError


def _oauth_error_for(response: httpx.Response, grant: str = "") -> SmartbrokerApiError:
    """Return the hierarchy member an OAuth error response maps to.

    ``invalid_grant`` is defined by RFC 6749 §5.2 for every grant type,
    so the grant that produced the response decides what it means: a
    dead session on the refresh grant, a refused code on the
    authorization-code grant.

    This is also the translation boundary's status vocabulary for the
    token endpoint. A caller-supplied client is handed to both the
    transport and this client, so a ``raise_for_status`` response hook
    fires here too, and mapping what it raises by status alone would
    answer a dead session with :class:`ValidationError`.

    Under such a hook, though, ``httpx`` has closed the response before
    the exception escapes, so the body is gone. A ``5xx`` is still a
    :class:`ServerError`, because the status survives, but every other
    error degrades from the member to the family: a plain
    :class:`AuthenticationError`. The family is what keeps a caller's
    handling correct, but the CLI's session-expired recovery is keyed
    on :class:`SessionInvalidError` specifically and will not fire.

    The mapping parses no problem document, so every error response
    fills ``response_content_type`` and ``response_excerpt``. Under a
    ``raise_for_status`` hook the content type is still set and the
    excerpt is ``None``.

    Args:
        response: The error response from the token or logout endpoint.
        grant: The OAuth grant type that produced the response, or an
            empty string when no grant applies (e.g. logout).

    Returns:
        :class:`AuthorizationCodeRejectedError` on ``invalid_grant``
        from the authorization-code grant,
        :class:`SessionInvalidError` on ``invalid_grant`` from the
        refresh grant — checked first, so it wins over the status —
        :class:`ServerError` on any other ``5xx``, else
        :class:`AuthenticationError`.
    """
    error, description = _read_oauth_error_body(response)
    status_code = response.status_code
    content_type = media_type(response)
    body_excerpt = excerpt(response)
    wording = ": ".join(filter(None, (error, description)))
    message = wording or bare_message(status_code, content_type)
    if error == _INVALID_GRANT and grant == _REFRESH_TOKEN_GRANT:
        return SessionInvalidError(
            f"{message}; {SESSION_RECOVERY}",
            cause=_classify_refresh_rejection(description),
            status_code=status_code,
            response_content_type=content_type,
            response_excerpt=body_excerpt,
            server_message=message,
        )
    error_class = _oauth_error_class(response, error, grant)
    return error_class(
        message,
        status_code=status_code,
        response_content_type=content_type,
        response_excerpt=body_excerpt,
    )


def _raise_for_oauth_error(response: httpx.Response, grant: str = "") -> None:
    """Raise the exception :func:`_oauth_error_for` maps *response* to.

    Args:
        response: The error response from the token or logout endpoint.
        grant: The OAuth grant type that produced the response, or an
            empty string when no grant applies (e.g. logout).

    Raises:
        SmartbrokerApiError: Always; the member depends on the response.
    """
    raise _oauth_error_for(response, grant)


def _parse_token_response(response: httpx.Response, grant: str) -> TokenResponse:
    """Parse a token endpoint response or raise on error."""
    if response.is_error:
        _raise_for_oauth_error(response, grant)
    return deserialize(response, TokenResponse)


class OAuthClient:  # noqa: WPS214  -- cohesive OAuth surface: token flow + session state share state via get_valid_access_token
    """OAuth2 Authorization Code + PKCE client.

    Manages token exchange, refresh, and logout against an OpenID
    Connect token endpoint.  Token state is held in memory.

    Args:
        client: httpx client for making HTTP requests.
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
        self._credentials_hook: Optional[CredentialsHook] = None
        self._session_expiry = SessionExpiryTracker()
        self._refresh_lock = RefreshLock()

    @property
    def access_token(self) -> Optional[str]:
        """Current access token, or None if not authenticated."""
        return self._access_token

    @property
    def refresh_token(self) -> Optional[str]:
        """Current refresh token, or None if not authenticated."""
        return self._refresh_token

    @property
    def refresh_expires_at(self) -> Optional[float]:
        """Session expiry in Unix epoch seconds, or None if unknown."""
        return self._session_expiry.expires_at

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
        """Return a valid access token, refreshing it ahead of expiry.

        The token is refreshed once it is inside the 60-second safety
        margin, so the bearer a request carries is still valid when the
        request arrives and no request has to be replayed after a 401.

        Callers on one client share a refresh: the first refreshes while
        the others wait, then find the bearer fresh. Each would otherwise
        post the same refresh token, and with rotating refresh tokens all
        but the first would be rejected.

        Returns:
            A valid access token string.

        Raises:
            AuthenticationError: If no tokens are available or refresh fails.
            ServerError: If the token endpoint answers with a 5xx status and
                the bearer has already expired.
            NetworkError: If the token endpoint could not be reached and the
                bearer has already expired.
        """
        if self.bearer_is_stale():
            with self._refresh_lock:
                if self.bearer_is_stale():
                    self._refresh_or_keep_valid_bearer()
        if not self._access_token:
            raise AuthenticationError("No access token available")
        return self._access_token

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
            ServerError: If the token endpoint answers with a 5xx status.
            NetworkError: If the token endpoint could not be reached.
            ResponseParseError: If the response body is unusable.
        """
        req = prepare_exchange(
            self._client_id,
            self._client_secret,
            code,
            redirect_uri,
            code_verifier,
        )
        grant = _AUTHORIZATION_CODE_GRANT
        with translating(
            _POST,
            self._token_url,
            on_status_error=functools.partial(_oauth_error_for, grant=grant),
        ):
            response = self._client.post(self._token_url, data=req.form)
        token = self._store_tokens(_parse_token_response(response, grant))
        logger.info("OAuth code exchanged, session active")
        return token

    def refresh_access_token(self) -> TokenResponse:
        """Refresh the access token using the stored refresh token.

        Returns:
            The new token response from the authorization server.

        Raises:
            AuthenticationError: If no refresh token is stored or refresh fails.
            ServerError: If the token endpoint answers with a 5xx status.
            NetworkError: If the token endpoint could not be reached.
            ResponseParseError: If the response body is unusable.
        """
        req = prepare_refresh(self._refresh_token, self._client_id, self._client_secret)
        grant = _REFRESH_TOKEN_GRANT
        with translating(
            _POST,
            self._token_url,
            on_status_error=functools.partial(_oauth_error_for, grant=grant),
        ):
            response = self._client.post(self._token_url, data=req.form)
        token = self._store_tokens(_parse_token_response(response, grant))
        logger.info("access token refreshed (expires in %ds)", int(token.expires_in))
        return token

    def logout(self) -> None:
        """End the server session and clear stored token state.

        The request authenticates the client and needs only the refresh
        token, so it succeeds after the access token has expired.

        What the logout endpoint answers is observed, not documented by the
        vendor. Repeating the logout request for a session an earlier logout
        ended answered success, as the first request did. The refusals seen,
        an invalid refresh token (400 ``invalid_grant``) and wrong client
        credentials (401 ``unauthorized_client``), are examples rather than
        a complete list; each raises a plain :class:`AuthenticationError`
        and keeps the tokens, because the session may still be open. What a
        session past its absolute end answers was not observed. A second
        call on the same client raises, because the first cleared the
        refresh token it would send.

        Raises:
            AuthenticationError: If no refresh token is stored or the
                endpoint refuses the logout.
            ServerError: If the logout endpoint answers with a 5xx status.
            NetworkError: If the logout endpoint could not be reached.
        """
        req = prepare_logout(self._client_id, self._client_secret, self._refresh_token)
        with translating(
            _POST,
            self._logout_url,
            on_status_error=_oauth_error_for,
        ):
            response = self._client.post(self._logout_url, data=req.form)
        if response.is_error:
            _raise_for_oauth_error(response)
        self._clear_tokens()
        logger.info("session terminated")

    def seed_tokens(
        self,
        access_token: str,
        refresh_token: str,
        expires_in: float,
        refresh_expires_at: Optional[float] = None,
    ) -> None:
        """Seed in-memory token state from an external source (e.g. disk cache).

        Args:
            access_token: The access token string.
            refresh_token: The refresh token string.
            expires_in: Seconds until the access token expires.
            refresh_expires_at: Session expiry in Unix epoch seconds, as
                ``refresh_expires_at`` reported it, or ``None`` when unknown.
        """
        self._access_token = access_token
        self._refresh_token = refresh_token
        self._token_expires_at = time.monotonic() + expires_in
        self._session_expiry.restore(refresh_expires_at)

    def snapshot_tokens(
        self,
    ) -> tuple[Optional[str], Optional[str], Optional[float]]:
        """Return the current in-memory token state.

        Returns:
            Tuple of (access_token, refresh_token, token_expires_at).
        """
        return (self._access_token, self._refresh_token, self._token_expires_at)

    def register_credentials_hook(self, hook: CredentialsHook) -> None:
        """Subscribe to credential pairs issued by the authorization server.

        The hook fires whenever an exchange or a refresh makes a new pair
        current — including a refresh the client performs implicitly from
        :meth:`get_valid_access_token` in the middle of an unrelated
        request.  It is the seam through which whoever owns the credential
        store keeps that store in step with the server's refresh-token
        rotation, so a rotation is never spent in memory and lost on exit.

        Seeding does not fire it: :meth:`seed_tokens` reads credentials in
        from a store rather than receiving new ones, and firing there would
        echo every load straight back to its origin.

        Args:
            hook: Callable taking ``(access_token, refresh_token,
                expires_in)``.  Runs synchronously in both the sync and the
                async client, so it must not block for long.
        """
        self._credentials_hook = hook

    def _clear_tokens(self) -> None:
        """Drop the whole token state, deadline included.

        The expiry deadline is what the freshness predicates read, so
        leaving it behind would have them report a session the client no
        longer holds any credential for.
        """
        self._access_token = None
        self._refresh_token = None
        self._token_expires_at = None
        self._session_expiry.clear()

    def _refresh_or_keep_valid_bearer(self) -> None:
        """Refresh the bearer, keeping it through a transient refresh failure.

        Inside the safety margin the current bearer still works, so an
        unreachable or failing token endpoint need not fail the request it
        would carry. Once the bearer has expired there is nothing to fall
        back to, and a rejected session is never transient; both propagate.
        """
        try:
            self.refresh_access_token()
        except (ServerError, NetworkError) as exc:
            if self.is_token_expired:
                raise
            logger.warning(
                "token refresh failed (%s); using the current bearer until it expires",
                type(exc).__name__,
            )

    def _store_tokens(self, token: TokenResponse) -> TokenResponse:
        """Update internal token state, notify the subscriber, return the token."""
        self._access_token = token.access_token
        self._refresh_token = token.refresh_token
        self._token_expires_at = time.monotonic() + token.expires_in
        self._session_expiry.record(token.refresh_expires_in)
        self._notify_credentials_hook(token)
        return token

    def _notify_credentials_hook(self, token: TokenResponse) -> None:
        """Hand the new credentials to the subscriber, absorbing its failures.

        A store the subscriber cannot write is a real problem, but not one
        worth failing an otherwise-successful request over — and letting it
        through would put an arbitrary exception on a public API's way out.
        Only the exception's type is reported: its message is the
        subscriber's, and a subscriber handed credentials can put them in
        there.
        """
        if self._credentials_hook is None:
            return
        try:
            self._credentials_hook(
                token.access_token,
                token.refresh_token,
                token.expires_in,
            )
        except Exception as exc:
            logger.warning(
                "credentials hook failed (%s); the store may now be stale",
                type(exc).__name__,
            )
