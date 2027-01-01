"""What a refusal from the login server leaves on the exception.

A caller reads ``response_content_type`` and ``response_excerpt`` off the
exception a token or logout call raised, on either client flavour.
"""

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest

from smartbroker_plus_sdk.exceptions import (
    AuthenticationError,
    AuthorizationCodeRejectedError,
    SessionInvalidError,
    SmartbrokerApiError,
)
from tests.transport._wire import (
    FLAVOURS,
    PORTFOLIO_ID,
    SYNC,
    raising_http_client,
    settle,
)
from .conftest import (
    EndpointCall,
    exchange,
    logout,
    make_async_oauth_client,
    make_oauth_client,
    refresh,
)

_HTML = "text/html"
_PROBLEM_JSON = "application/problem+json"
_HTML_PAGE = b"<html><body>403 Forbidden</body></html>"
_DEAD_GRANT = {"error": "invalid_grant", "error_description": "Session not active"}
_DEAD_GRANT_EXCERPT = '{"error": "invalid_grant", "error_description": "***"}'
_EVERY_CALL = [
    pytest.param(exchange, id="exchange"),
    pytest.param(refresh, id="refresh"),
    pytest.param(logout, id="logout"),
]
_Handler = Callable[[httpx.Request], httpx.Response]


def _answering(status: int, content: bytes, content_type: str) -> _Handler:
    def _handler(request: httpx.Request) -> httpx.Response:
        headers = {"content-type": content_type}
        return httpx.Response(status, content=content, headers=headers)

    return _handler


def _answering_json(
    status: int, body: object, content_type: str = "application/json"
) -> _Handler:
    return _answering(status, json.dumps(body).encode(), content_type)


def _oauth_client(flavour: str, raw: Any) -> Any:
    make = make_oauth_client if flavour == SYNC else make_async_oauth_client
    oauth = make(raw)
    oauth.seed_tokens("access", "refresh", 300)
    return oauth


async def _refusal_over(
    flavour: str, call: EndpointCall, raw: Any
) -> SmartbrokerApiError:
    with pytest.raises(SmartbrokerApiError) as caught:
        await settle(call(_oauth_client(flavour, raw)))
    return caught.value


async def _refusal(
    flavour: str, call: EndpointCall, handler: _Handler
) -> SmartbrokerApiError:
    """The exception ``call`` raises when the login server answers ``handler``."""
    client_cls: type[Any] = httpx.Client if flavour == SYNC else httpx.AsyncClient
    raw = client_cls(transport=httpx.MockTransport(handler))
    return await _refusal_over(flavour, call, raw)


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", FLAVOURS)
@pytest.mark.parametrize("call", _EVERY_CALL)
class TestEveryRefusalCarriesBothFacts:
    """The login server's answers are no problem documents to the SDK."""

    async def test_a_gateway_page_is_named_in_the_bare_message(
        self, flavour: str, call: EndpointCall
    ) -> None:
        handler = _answering(403, _HTML_PAGE, _HTML)

        refusal = await _refusal(flavour, call, handler)

        assert str(refusal) == "HTTP 403 (text/html)"
        assert refusal.response_content_type == _HTML
        assert refusal.response_excerpt == f"<not JSON, {len(_HTML_PAGE)} bytes>"

    async def test_a_problem_document_fills_them_too(
        self, flavour: str, call: EndpointCall
    ) -> None:
        body = {"status": 403, "title": "Forbidden"}
        handler = _answering_json(403, body, _PROBLEM_JSON)

        refusal = await _refusal(flavour, call, handler)

        assert str(refusal) == "HTTP 403 (application/problem+json)"
        assert refusal.response_content_type == _PROBLEM_JSON
        assert refusal.response_excerpt == '{"status": 403, "title": "***"}'

    async def test_the_excerpt_masks_what_the_message_repeats(
        self, flavour: str, call: EndpointCall
    ) -> None:
        description = f"client of portfolio {PORTFOLIO_ID} is unknown"
        body = {
            "error": "invalid_client",
            "error_description": description,
            "holder": PORTFOLIO_ID,
        }
        handler = _answering_json(401, body)

        refusal = await _refusal(flavour, call, handler)

        assert str(refusal) == f"invalid_client: {description}"
        assert refusal.response_excerpt == (
            '{"error": "invalid_client", "error_description": "***",'
            ' "other_fields": 1}'
        )

    async def test_under_a_raising_hook_only_the_content_type_is_left(
        self, flavour: str, call: EndpointCall
    ) -> None:
        def _streamed(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                403,
                stream=httpx.ByteStream(_HTML_PAGE),
                headers={"content-type": _HTML},
            )

        raw = raising_http_client(flavour, _streamed)

        refusal = await _refusal_over(flavour, call, raw)

        assert isinstance(refusal, AuthenticationError)
        assert str(refusal) == "HTTP 403 (text/html)"
        assert refusal.response_content_type == _HTML
        assert refusal.response_excerpt is None


@pytest.mark.asyncio
@pytest.mark.parametrize("flavour", FLAVOURS)
class TestInvalidGrantCarriesBothFacts:
    """The grant-specific members carry the facts like any other refusal."""

    async def test_a_dead_session(self, flavour: str) -> None:
        handler = _answering_json(400, _DEAD_GRANT)

        refusal = await _refusal(flavour, refresh, handler)

        assert isinstance(refusal, SessionInvalidError)
        assert str(refusal).startswith("invalid_grant: Session not active; ")
        assert refusal.server_message == "invalid_grant: Session not active"
        assert refusal.response_content_type == "application/json"
        assert refusal.response_excerpt == _DEAD_GRANT_EXCERPT

    async def test_a_refused_code(self, flavour: str) -> None:
        handler = _answering_json(400, _DEAD_GRANT)

        refusal = await _refusal(flavour, exchange, handler)

        assert isinstance(refusal, AuthorizationCodeRejectedError)
        assert str(refusal) == "invalid_grant: Session not active"
        assert refusal.response_content_type == "application/json"
        assert refusal.response_excerpt == _DEAD_GRANT_EXCERPT
