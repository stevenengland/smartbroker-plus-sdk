"""An unusable body from an auth endpoint stays inside the hierarchy."""

# Exercises internal OAuth layer; retains internal imports per public-surface exception rule (see issue #45).

from typing import cast

import httpx
import pytest
from mockito import mock, when

from smartbroker_plus_sdk import ResponseParseError

from .conftest import make_async_oauth_client, make_oauth_client

_NOT_JSON = "<html><body>502 Bad Gateway</body></html>"
_WRONG_SHAPE = '{"unexpected": true}'


def _body(text: str, status: int = 200) -> httpx.Response:
    return httpx.Response(
        status, text=text, request=httpx.Request("GET", "https://api.test/x")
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
