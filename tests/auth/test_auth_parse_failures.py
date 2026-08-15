"""An unusable body from an auth endpoint stays inside the hierarchy."""

# Exercises internal OAuth layer; retains internal imports per public-surface exception rule (see issue #45).

from typing import cast

import httpx
import pytest
from mockito import mock, when

from smartbroker_plus_sdk import ResponseParseError
from smartbroker_plus_sdk._auth._two_factor import TwoFactorClient
from smartbroker_plus_sdk._auth._two_factor_async import AsyncTwoFactorClient
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)
from smartbroker_plus_sdk._transport._auth_policy import (
    AsyncNoAuthPolicy,
    NoAuthPolicy,
)

from .conftest import make_async_oauth_client, make_oauth_client

_BEARER = "test-bearer-token"
_TOKEN_ID = "token-1"
_BASE = "https://api.test/token-service/api/v1"

_NOT_JSON = "<html><body>502 Bad Gateway</body></html>"
_WRONG_SHAPE = '{"unexpected": true}'
_NO_STATUS_FIELD = '{"id": "token-1"}'
_UNKNOWN_STATUS = '{"status": "MADE_UP"}'
_STATUS_NOT_AN_OBJECT = '["APPROVED"]'
# HTTP 418 is the vendor's approval-required signal on token creation.
_APPROVAL_REQUIRED_STATUS = 418


def _body(text: str, status: int = 200) -> httpx.Response:
    return httpx.Response(
        status, text=text, request=httpx.Request("GET", "https://api.test/x")
    )


def _sync_two_factor(response: httpx.Response) -> TwoFactorClient:
    raw = cast(httpx.Client, mock(httpx.Client))
    when(raw).request(...).thenReturn(response)
    return TwoFactorClient(
        http=HttpTransport(client=raw, auth=NoAuthPolicy()), token_service_base=_BASE
    )


def _async_two_factor(response: httpx.Response) -> AsyncTwoFactorClient:
    raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
    when(raw).request(...).thenReturn(response)
    return AsyncTwoFactorClient(
        http=AsyncHttpTransport(client=raw, auth=AsyncNoAuthPolicy()),
        token_service_base=_BASE,
    )


class TestTokenEndpointBody:
    """`exchange` and `refresh` parse the authorization server's answer."""

    @pytest.mark.parametrize(
        "text", [_NOT_JSON, _WRONG_SHAPE], ids=["not-json", "wrong-shape"]
    )
    def test_unusable_token_body_leaves_as_parse_error(self, text: str) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).post(...).thenReturn(_body(text))
        oauth = make_oauth_client(raw)

        with pytest.raises(ResponseParseError) as caught:
            oauth.exchange_authorization_code("code", "https://r.co", "v")

        assert caught.value.status_code == 200
        assert caught.value.__cause__ is not None

    @pytest.mark.asyncio()
    @pytest.mark.parametrize(
        "text", [_NOT_JSON, _WRONG_SHAPE], ids=["not-json", "wrong-shape"]
    )
    async def test_async_unusable_token_body_leaves_as_parse_error(
        self, text: str
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).post(...).thenReturn(_body(text))
        oauth = make_async_oauth_client(raw)

        with pytest.raises(ResponseParseError) as caught:
            await oauth.exchange_authorization_code("code", "https://r.co", "v")

        assert caught.value.status_code == 200
        assert caught.value.__cause__ is not None


class TestTwoFactorCreateBody:
    """`create_token` parses both the success body and the 418 body."""

    def test_unusable_success_body_leaves_as_parse_error(self) -> None:
        client = _sync_two_factor(_body(_NOT_JSON))

        with pytest.raises(ResponseParseError):
            client.create_token(_BEARER)

    def test_unusable_approval_body_leaves_as_parse_error(self) -> None:
        client = _sync_two_factor(_body(_NOT_JSON, _APPROVAL_REQUIRED_STATUS))

        with pytest.raises(ResponseParseError):
            client.create_token(_BEARER)

    def test_unusable_refresh_body_leaves_as_parse_error(self) -> None:
        client = _sync_two_factor(_body(_WRONG_SHAPE))

        with pytest.raises(ResponseParseError):
            client.refresh_token(_TOKEN_ID, _BEARER)

    @pytest.mark.asyncio()
    async def test_async_unusable_success_body_leaves_as_parse_error(self) -> None:
        client = _async_two_factor(_body(_NOT_JSON))

        with pytest.raises(ResponseParseError):
            await client.create_token(_BEARER)

    @pytest.mark.asyncio()
    async def test_async_unusable_refresh_body_leaves_as_parse_error(self) -> None:
        client = _async_two_factor(_body(_WRONG_SHAPE))

        with pytest.raises(ResponseParseError):
            await client.refresh_token(_TOKEN_ID, _BEARER)


class TestTwoFactorStatusBody:
    """`get_token_status` indexes a key and builds an enum — two more leaks."""

    @pytest.mark.parametrize(
        "text",
        [_NOT_JSON, _NO_STATUS_FIELD, _UNKNOWN_STATUS, _STATUS_NOT_AN_OBJECT],
        ids=["not-json", "no-status-field", "unknown-status", "not-an-object"],
    )
    def test_unusable_status_body_leaves_as_parse_error(self, text: str) -> None:
        client = _sync_two_factor(_body(text))

        with pytest.raises(ResponseParseError) as caught:
            client.get_token_status(_TOKEN_ID, _BEARER)

        assert caught.value.status_code == 200

    @pytest.mark.asyncio()
    @pytest.mark.parametrize(
        "text",
        [_NO_STATUS_FIELD, _UNKNOWN_STATUS],
        ids=["no-status-field", "unknown-status"],
    )
    async def test_async_unusable_status_body_leaves_as_parse_error(
        self, text: str
    ) -> None:
        client = _async_two_factor(_body(text))

        with pytest.raises(ResponseParseError):
            await client.get_token_status(_TOKEN_ID, _BEARER)
