"""Shared test helpers for OAuth2 auth tests."""

from collections.abc import Callable
from typing import Any, cast

import httpx
from mockito import mock, when

from smartbroker_plus_sdk import AsyncOAuthClient, OAuthClient

TOKEN_URL = "https://auth.example.com/realms/test/protocol/openid-connect/token"
LOGOUT_URL = "https://auth.example.com/realms/test/protocol/openid-connect/logout"
CLIENT_ID = "test_client"
CLIENT_SECRET = "test_secret"

# A token or logout call, applied to either client flavour: the sync call
# returns its result and the async one an awaitable, so one table drives both.
EndpointCall = Callable[[Any], Any]


def exchange(oauth: Any) -> Any:
    """Exchange an authorization code for tokens."""
    return oauth.exchange_authorization_code("code", "https://r.co", "v")


def refresh(oauth: Any) -> Any:
    """Refresh the access token."""
    return oauth.refresh_access_token()


def logout(oauth: Any) -> Any:
    """End the server session."""
    return oauth.logout()


def token_json() -> dict[str, object]:
    """Standard successful token endpoint response."""
    return {
        "access_token": "new_access",
        "refresh_token": "new_refresh",
        "expires_in": 300,
        "token_type": "Bearer",
    }


def make_oauth_client(
    raw_client: httpx.Client,
) -> OAuthClient:
    """Create a sync OAuthClient with standard test credentials."""
    return OAuthClient(
        client=raw_client,
        token_url=TOKEN_URL,
        client_id=CLIENT_ID,
        client_secret=CLIENT_SECRET,
    )


def make_async_oauth_client(
    raw_client: httpx.AsyncClient,
) -> AsyncOAuthClient:
    """Create an async OAuthClient with standard test credentials."""
    return AsyncOAuthClient(
        client=raw_client,
        token_url=TOKEN_URL,
        client_id=CLIENT_ID,
        client_secret=CLIENT_SECRET,
    )


def authenticated_sync_client(
    raw_client: httpx.Client,
) -> OAuthClient:
    """Create a sync OAuthClient with tokens already exchanged."""
    when(raw_client).post(...).thenReturn(
        httpx.Response(200, json=token_json()),
    )
    oauth = make_oauth_client(raw_client)
    oauth.exchange_authorization_code("code", "https://r.co", "v")
    return oauth


async def authenticated_async_client(
    raw_client: httpx.AsyncClient,
) -> AsyncOAuthClient:
    """Create an async OAuthClient with tokens already exchanged."""
    when(raw_client).post(...).thenReturn(
        httpx.Response(200, json=token_json()),
    )
    oauth = make_async_oauth_client(raw_client)
    await oauth.exchange_authorization_code("code", "https://r.co", "v")
    return oauth


def mock_async_client(response: httpx.Response) -> httpx.AsyncClient:
    """Create a mocked AsyncClient returning the given response."""
    raw_client = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
    when(raw_client).post(...).thenReturn(response)
    return raw_client
