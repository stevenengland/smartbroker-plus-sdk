"""Shared test helpers for OAuth2 auth tests."""

import json
from collections.abc import Callable
from typing import Any, cast

import httpx
import pytest
from mockito import mock, when

from smartbroker_plus_sdk import AsyncOAuthClient, OAuthClient
from smartbroker_plus_sdk.exceptions import SmartbrokerApiError
from tests.transport._wire import SYNC, settle

TOKEN_URL = "https://auth.example.com/realms/test/protocol/openid-connect/token"
LOGOUT_URL = "https://auth.example.com/realms/test/protocol/openid-connect/logout"
CLIENT_ID = "test_client"
CLIENT_SECRET = "test_secret"

# A token or logout call, applied to either client flavour: the sync call
# returns its result and the async one an awaitable, so one table drives both.
EndpointCall = Callable[[Any], Any]

# How a stubbed login server answers a request.
Handler = Callable[[httpx.Request], httpx.Response]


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


def answering(status: int, content: bytes, content_type: str) -> Handler:
    """A login server that answers every request with ``content``."""

    def _handler(request: httpx.Request) -> httpx.Response:
        headers = {"content-type": content_type}
        return httpx.Response(status, content=content, headers=headers)

    return _handler


def answering_json(
    status: int, body: object, content_type: str = "application/json"
) -> Handler:
    """A login server that answers every request with ``body`` as JSON."""
    return answering(status, json.dumps(body).encode(), content_type)


def _seeded_client(flavour: str, raw_client: Any) -> Any:
    make = make_oauth_client if flavour == SYNC else make_async_oauth_client
    oauth = make(raw_client)
    oauth.seed_tokens("access", "refresh", 300)
    return oauth


async def refusal_over(
    flavour: str, call: EndpointCall, raw_client: Any
) -> SmartbrokerApiError:
    """The exception ``call`` raises on ``flavour`` over ``raw_client``."""
    with pytest.raises(SmartbrokerApiError) as caught:
        await settle(call(_seeded_client(flavour, raw_client)))
    return caught.value


async def refusal_from(
    flavour: str, call: EndpointCall, handler: Handler
) -> SmartbrokerApiError:
    """The exception ``call`` raises when the login server answers ``handler``."""
    client_cls: type[Any] = httpx.Client if flavour == SYNC else httpx.AsyncClient
    raw_client = client_cls(transport=httpx.MockTransport(handler))
    return await refusal_over(flavour, call, raw_client)
