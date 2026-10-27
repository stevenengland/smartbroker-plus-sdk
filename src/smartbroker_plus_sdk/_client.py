"""Sync and async entry-point clients for the Smartbroker+ API."""

import warnings

import httpx

from smartbroker_plus_sdk._client_mixins import (
    ClientResourcesMixin as _SyncClientResourcesMixin,
)
from smartbroker_plus_sdk._client_mixins_async import (
    ClientResourcesMixin as _AsyncClientResourcesMixin,
)
from smartbroker_plus_sdk._auth import _oauth as oauth
from smartbroker_plus_sdk._auth import _oauth_async as oauth_async
from smartbroker_plus_sdk._auth._two_factor import TwoFactorClient
from smartbroker_plus_sdk._auth._two_factor_async import AsyncTwoFactorClient
from smartbroker_plus_sdk._logging import auto_configure_from_env
from smartbroker_plus_sdk._models._auth import TokenResponse
from smartbroker_plus_sdk._transport._auth_policy import (
    AsyncBearerOnlyPolicy,
    AsyncNoAuthPolicy,
    BearerOnlyPolicy,
    NoAuthPolicy,
)
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)
from smartbroker_plus_sdk._transport._logging_transport import LoggingTransport
from smartbroker_plus_sdk._transport._logging_transport_async import (
    AsyncLoggingTransport,
)
from smartbroker_plus_sdk._transport import _two_factor_guard as guard
from smartbroker_plus_sdk._two_factor_migration import (
    warn_two_factor_deprecated,
)
from smartbroker_plus_sdk._resources._account_transactions import AccountTransactions
from smartbroker_plus_sdk._resources._account_transactions_async import (
    AsyncAccountTransactions,
)
from smartbroker_plus_sdk._resources._cost_report import CostReports
from smartbroker_plus_sdk._resources._cost_report_async import AsyncCostReports
from smartbroker_plus_sdk._resources._order_modifications import OrderModifications
from smartbroker_plus_sdk._resources._order_modifications_async import (
    AsyncOrderModifications,
)
from smartbroker_plus_sdk._resources._orders import Orders
from smartbroker_plus_sdk._resources._orders_async import AsyncOrders
from smartbroker_plus_sdk._resources._portfolios import Portfolios
from smartbroker_plus_sdk._resources._portfolios_async import AsyncPortfolios
from smartbroker_plus_sdk._resources._positions import Positions
from smartbroker_plus_sdk._resources._positions_async import AsyncPositions
from smartbroker_plus_sdk._resources._tradeability import Tradeability
from smartbroker_plus_sdk._resources._tradeability_async import AsyncTradeability
from smartbroker_plus_sdk._resources._marketstate import Marketstate
from smartbroker_plus_sdk._resources._marketstate_async import AsyncMarketstate
from smartbroker_plus_sdk._resources._health import Health
from smartbroker_plus_sdk._resources._health_async import AsyncHealth
from smartbroker_plus_sdk._resources._profile import Profile
from smartbroker_plus_sdk._resources._profile_async import AsyncProfile
from smartbroker_plus_sdk._resources._exchange_mapping import ExchangeMappingResource
from smartbroker_plus_sdk._resources._exchange_mapping_async import (
    AsyncExchangeMappingResource,
)
from smartbroker_plus_sdk._resources._transactions import TransactionsResource
from smartbroker_plus_sdk._resources._transactions_async import (
    AsyncTransactionsResource,
)

_DEFAULT_TOKEN_SERVICE_BASE = "/token-service/api/v1"

# httpx defaults to a five second timeout on every phase, which several
# Smartbroker+ endpoints exceed under load — order modification-properties
# on a freshly placed order has been observed to stall for tens of seconds.
# A stall that outlives the transport's retry budget surfaces as a
# ReadTimeout, so the clients we build ourselves wait considerably longer.
DEFAULT_TIMEOUT_SECONDS = 30.0

_API_KEY_DEPRECATION = (
    "The 'api_key' parameter is deprecated: the Smartbroker+ API no longer "
    "accepts the X-API-KEY header, so the value is never sent. The parameter "
    "is retained only for backward compatibility and will be removed in the "
    "next major release."
)


def _warn_if_api_key_supplied(api_key: str | None) -> None:
    """Emit a DeprecationWarning when a non-empty api_key is supplied.

    Args:
        api_key: The api_key value passed to a client constructor.
    """
    if api_key:
        warnings.warn(_API_KEY_DEPRECATION, DeprecationWarning, stacklevel=3)


class SmartbrokerClient(_SyncClientResourcesMixin):
    """Sync entry point for the Smartbroker+ API.

    Wires together transport, OAuth, and resource layers into a single
    client that can authenticate and call API endpoints.

    Args:
        base_url: Base URL of the Smartbroker+ API (required, no default).
        token_url: Full URL of the OAuth2 token endpoint.
        api_key: Deprecated and ignored. The Smartbroker+ API no longer
            accepts the ``X-API-KEY`` header, so this value is never sent;
            supplying a non-empty value emits a ``DeprecationWarning``. The
            parameter is retained for backward compatibility and will be
            removed in the next major release.
        client_id: OAuth2 client identifier.
        client_secret: OAuth2 client secret (optional for public clients).
        httpx_client: Pre-configured httpx.Client (created internally
            when not provided). Supplied verbatim — its own timeout
            configuration is left untouched.
        token_service_base: Base path for the 2FA token service.
            Deprecated: the second factor moves into the login flow and
            the token service is removed in 1.0. Supplying a non-default
            value emits a ``DeprecationWarning`` once the migration
            switch is off.
        timeout: Seconds allowed per request phase for the internally
            created client. Ignored when ``httpx_client`` is supplied.
    """

    def __init__(  # noqa: WPS211
        self,
        base_url: str,
        token_url: str,
        api_key: str | None = None,
        client_id: str = "",
        client_secret: str = "",
        httpx_client: httpx.Client | None = None,
        token_service_base: str = _DEFAULT_TOKEN_SERVICE_BASE,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        if not base_url:
            raise TypeError("base_url must not be empty")
        _warn_if_api_key_supplied(api_key)
        if token_service_base != _DEFAULT_TOKEN_SERVICE_BASE:
            warn_two_factor_deprecated()
        auto_configure_from_env()
        self._owns_client = httpx_client is None
        self._httpx = httpx_client or httpx.Client(
            base_url=base_url,
            transport=LoggingTransport(httpx.HTTPTransport()),
            timeout=httpx.Timeout(timeout),
        )
        self._oauth = oauth.OAuthClient(
            client=self._httpx,
            token_url=token_url,
            client_id=client_id,
            client_secret=client_secret,
        )
        self._http = HttpTransport(
            client=self._httpx,
            auth=BearerOnlyPolicy(self._oauth.get_valid_access_token),
        )
        self._bearer = HttpTransport(
            client=self._httpx,
            auth=BearerOnlyPolicy(self._oauth.get_valid_access_token),
        )
        self._two_factor = TwoFactorClient._for_client_wiring(
            http=HttpTransport(client=self._httpx, auth=NoAuthPolicy()),
            token_service_base=token_service_base,
            base_url=base_url,
        )
        self._http_guard = guard.TwoFactorGuardedHttpTransport(
            http=self._http,
            two_factor=self._two_factor,
            bearer_source=self._oauth.get_valid_access_token,
            options=guard.TwoFactorGuardOptions(
                cascade=guard.TwoFactorCascade(
                    bearer_is_stale=self._oauth.bearer_is_stale,
                    bearer_refresher=self._oauth.refresh_access_token,
                )
            ),
        )
        self._orders = Orders(self._http, http_guard=self._http_guard)
        self._portfolios = Portfolios(self._http)
        self._positions = Positions(self._http)
        self._tradeability = Tradeability(self._http)
        self._cost_report = CostReports(self._http)
        self._account_transactions = AccountTransactions(self._http)
        self._order_modifications = OrderModifications(
            self._http, http_guard=self._http_guard
        )
        self._marketstate = Marketstate(self._http)
        self._profile = Profile(self._http)
        self._health = Health(self._http)
        self._exchange_mapping = ExchangeMappingResource(http=self._bearer)
        self._transactions = TransactionsResource(http=self._bearer)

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
        """
        return self._oauth.exchange_authorization_code(
            code,
            redirect_uri,
            code_verifier,
        )

    def refresh_access_token(self) -> TokenResponse:
        """Refresh the access token using the stored refresh token.

        Returns:
            The new token response from the authorization server.

        Raises:
            AuthenticationError: If no refresh token is stored or refresh fails.
            ServerError: If the token endpoint answers with a 5xx status.
        """
        return self._oauth.refresh_access_token()

    def get_valid_access_token(self) -> str:
        """Return a valid access token, refreshing automatically if expired.

        Returns:
            A valid access token string.

        Raises:
            AuthenticationError: If no tokens are available or refresh fails.
            ServerError: If the token endpoint answers with a 5xx status.
        """
        return self._oauth.get_valid_access_token()

    def logout(self) -> None:
        """Revoke tokens and clear stored token state.

        Raises:
            AuthenticationError: If no tokens are stored or logout fails.
            ServerError: If the logout endpoint answers with a 5xx status.
        """
        self._oauth.logout()

    def set_credentials(
        self,
        access_token: str,
        refresh_token: str,
        expires_in: float,
    ) -> None:
        """Seed in-memory OAuth credentials from an external source.

        Use this to inject tokens obtained out-of-band (cached on disk,
        passed in by an embedding application, or returned from a
        higher-level browser flow) without going through
        :meth:`exchange_authorization_code`.

        Args:
            access_token: The access token string.
            refresh_token: The refresh token string.
            expires_in: Seconds until the access token expires.
        """
        self._oauth.seed_tokens(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_in=expires_in,
        )

    def register_credentials_hook(self, hook: oauth.CredentialsHook) -> None:
        """Subscribe to credentials issued by the authorization server.

        The hook is called with ``(access_token, refresh_token, expires_in)``
        whenever an authorization-code exchange or a refresh — including one
        the client performs implicitly on an expired access token — makes a
        new pair current. It is not called by :meth:`set_credentials`, which
        reads credentials in from a store rather than receiving new ones.

        Whoever owns the store the credentials came from should subscribe:
        a refresh rotates the refresh token, and a store that keeps serving
        the spent one leaves the next session unable to authenticate.

        Args:
            hook: Callable invoked with the credentials that just became
                current. Exceptions it raises are logged, not propagated.
        """
        self._oauth.register_credentials_hook(hook)

    def set_two_factor_source(self, source: guard.SyncTwoFactorSource) -> None:
        """Install a cache-first 2FA token source on the guarded transport.

        When set, every guarded request invokes ``source(bearer)`` to
        obtain a 2FA token id instead of minting a fresh one per call.
        This is the seam that lets a long-running session reuse a single
        approval across many guarded API calls.

        Deprecated: the second factor moves into the login flow, after
        which a guarded request sends no 2FA header and an installed
        source is never consulted. Removed in 1.0; calling this emits a
        ``DeprecationWarning`` once the migration switch is off.

        Args:
            source: Callable taking the current bearer token and returning
                an approved 2FA token id.
        """
        warn_two_factor_deprecated()
        self._http_guard._two_factor_source = source


class AsyncSmartbrokerClient(_AsyncClientResourcesMixin):
    """Async entry point for the Smartbroker+ API.

    Async counterpart to :class:`SmartbrokerClient`.

    Args:
        base_url: Base URL of the Smartbroker+ API (required, no default).
        token_url: Full URL of the OAuth2 token endpoint.
        api_key: Deprecated and ignored. The Smartbroker+ API no longer
            accepts the ``X-API-KEY`` header, so this value is never sent;
            supplying a non-empty value emits a ``DeprecationWarning``. The
            parameter is retained for backward compatibility and will be
            removed in the next major release.
        client_id: OAuth2 client identifier.
        client_secret: OAuth2 client secret (optional for public clients).
        httpx_client: Pre-configured httpx.AsyncClient (created internally
            when not provided). Supplied verbatim — its own timeout
            configuration is left untouched.
        token_service_base: Base path for the 2FA token service.
            Deprecated: the second factor moves into the login flow and
            the token service is removed in 1.0. Supplying a non-default
            value emits a ``DeprecationWarning`` once the migration
            switch is off.
        timeout: Seconds allowed per request phase for the internally
            created client. Ignored when ``httpx_client`` is supplied.
    """

    def __init__(  # noqa: WPS211
        self,
        base_url: str,
        token_url: str,
        api_key: str | None = None,
        client_id: str = "",
        client_secret: str = "",
        httpx_client: httpx.AsyncClient | None = None,
        token_service_base: str = _DEFAULT_TOKEN_SERVICE_BASE,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        if not base_url:
            raise TypeError("base_url must not be empty")
        _warn_if_api_key_supplied(api_key)
        if token_service_base != _DEFAULT_TOKEN_SERVICE_BASE:
            warn_two_factor_deprecated()
        auto_configure_from_env()
        self._owns_client = httpx_client is None
        self._httpx = httpx_client or httpx.AsyncClient(
            base_url=base_url,
            transport=AsyncLoggingTransport(httpx.AsyncHTTPTransport()),
            timeout=httpx.Timeout(timeout),
        )
        self._oauth = oauth_async.AsyncOAuthClient(
            client=self._httpx,
            token_url=token_url,
            client_id=client_id,
            client_secret=client_secret,
        )
        self._http = AsyncHttpTransport(
            client=self._httpx,
            auth=AsyncBearerOnlyPolicy(self._oauth.get_valid_access_token),
        )
        self._bearer = AsyncHttpTransport(
            client=self._httpx,
            auth=AsyncBearerOnlyPolicy(self._oauth.get_valid_access_token),
        )
        self._two_factor = AsyncTwoFactorClient._for_client_wiring(
            http=AsyncHttpTransport(client=self._httpx, auth=AsyncNoAuthPolicy()),
            token_service_base=token_service_base,
            base_url=base_url,
        )
        self._http_guard = guard.AsyncTwoFactorGuardedHttpTransport(
            http=self._http,
            two_factor=self._two_factor,
            bearer_source=self._oauth.get_valid_access_token,
            options=guard.AsyncTwoFactorGuardOptions(
                cascade=guard.AsyncTwoFactorCascade(
                    bearer_is_stale=self._oauth.bearer_is_stale,
                    bearer_refresher=self._oauth.refresh_access_token,
                )
            ),
        )
        self._orders = AsyncOrders(self._http, http_guard=self._http_guard)
        self._portfolios = AsyncPortfolios(self._http)
        self._positions = AsyncPositions(self._http)
        self._tradeability = AsyncTradeability(self._http)
        self._cost_report = AsyncCostReports(self._http)
        self._account_transactions = AsyncAccountTransactions(self._http)
        self._order_modifications = AsyncOrderModifications(
            self._http, http_guard=self._http_guard
        )
        self._marketstate = AsyncMarketstate(self._http)
        self._profile = AsyncProfile(self._http)
        self._health = AsyncHealth(self._http)
        self._exchange_mapping = AsyncExchangeMappingResource(http=self._bearer)
        self._transactions = AsyncTransactionsResource(http=self._bearer)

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
            ServerError: If the token endpoint answers with a 5xx status.
        """
        return await self._oauth.exchange_authorization_code(
            code,
            redirect_uri,
            code_verifier,
        )

    async def refresh_access_token(self) -> TokenResponse:
        """Refresh the access token using the stored refresh token.

        Returns:
            The new token response from the authorization server.

        Raises:
            AuthenticationError: If no refresh token is stored or refresh fails.
            ServerError: If the token endpoint answers with a 5xx status.
        """
        return await self._oauth.refresh_access_token()

    async def get_valid_access_token(self) -> str:
        """Return a valid access token, refreshing automatically if expired.

        Returns:
            A valid access token string.

        Raises:
            AuthenticationError: If no tokens are available or refresh fails.
            ServerError: If the token endpoint answers with a 5xx status.
        """
        return await self._oauth.get_valid_access_token()

    async def logout(self) -> None:
        """Revoke tokens and clear stored token state.

        Raises:
            AuthenticationError: If no tokens are stored or logout fails.
            ServerError: If the logout endpoint answers with a 5xx status.
        """
        await self._oauth.logout()

    def set_credentials(
        self,
        access_token: str,
        refresh_token: str,
        expires_in: float,
    ) -> None:
        """Seed in-memory OAuth credentials from an external source.

        Async counterpart to :meth:`SmartbrokerClient.set_credentials`.
        Token-state mutation itself is synchronous; the async client
        exposes the same seam for symmetry with the rest of the API.

        Args:
            access_token: The access token string.
            refresh_token: The refresh token string.
            expires_in: Seconds until the access token expires.
        """
        self._oauth.seed_tokens(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_in=expires_in,
        )

    def register_credentials_hook(self, hook: oauth_async.CredentialsHook) -> None:
        """Subscribe to credentials issued by the authorization server.

        Async counterpart to
        :meth:`SmartbrokerClient.register_credentials_hook`. The hook itself
        is an ordinary callable in both flavors — persisting credentials is
        the subscriber's business, and an awaitable hook would have no sync
        twin.

        Args:
            hook: Callable invoked with the credentials that just became
                current. Exceptions it raises are logged, not propagated.
        """
        self._oauth.register_credentials_hook(hook)

    def set_two_factor_source(self, source: guard.AsyncTwoFactorSource) -> None:
        """Install an async cache-first 2FA token source on the guarded transport.

        Async counterpart to
        :meth:`SmartbrokerClient.set_two_factor_source`, deprecated on the
        same terms and removed in 1.0.

        Args:
            source: Async callable taking the current bearer token and
                returning an approved 2FA token id.
        """
        warn_two_factor_deprecated()
        self._http_guard._two_factor_source = source
