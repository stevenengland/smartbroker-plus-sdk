"""Tests for classifying token-endpoint error responses."""

from collections.abc import Callable
from typing import Any, cast

import httpx
import pytest
from mockito import mock, when

from smartbroker_plus_sdk.exceptions import (
    AuthenticationError,
    AuthorizationCodeRejectedError,
    ServerError,
    SessionInvalidCause,
    SessionInvalidError,
    SmartbrokerApiError,
)
from .conftest import authenticated_async_client, authenticated_sync_client

# A token-endpoint call, applied to either client flavour: the sync call
# returns its result and the async one an awaitable, so one table drives both.
_EndpointCall = Callable[[Any], Any]


def _exchange(oauth: Any) -> Any:
    return oauth.exchange_authorization_code("code", "https://r.co", "v")


def _refresh(oauth: Any) -> Any:
    return oauth.refresh_access_token()


def _logout(oauth: Any) -> Any:
    return oauth.logout()


_ENDPOINT_ERROR_CASES = [
    pytest.param(
        _exchange,
        400,
        {"error": "invalid_grant", "error_description": "Code not valid"},
        AuthorizationCodeRejectedError,
        id="refused-code",
    ),
    pytest.param(
        _refresh,
        400,
        {"error": "invalid_grant", "error_description": "Session not active"},
        SessionInvalidError,
        id="dead-session",
    ),
    pytest.param(
        _exchange,
        401,
        {"error": "unauthorized_client"},
        AuthenticationError,
        id="other-token-error",
    ),
    pytest.param(
        _logout,
        400,
        {"error": "invalid_request"},
        AuthenticationError,
        id="failed-logout",
    ),
    pytest.param(
        _refresh,
        503,
        {"error": "temporarily_unavailable"},
        ServerError,
        id="token-endpoint-5xx",
    ),
    pytest.param(
        _exchange,
        500,
        {"error": "server_error"},
        ServerError,
        id="exchange-5xx",
    ),
    pytest.param(
        _logout,
        502,
        {"error": "bad_gateway"},
        ServerError,
        id="logout-5xx",
    ),
    pytest.param(
        _refresh,
        429,
        {"error": "slow_down"},
        AuthenticationError,
        id="too-many-requests-stays-authentication",
    ),
    pytest.param(
        _refresh,
        408,
        {"error": "request_timeout"},
        AuthenticationError,
        id="request-timeout-stays-authentication",
    ),
    pytest.param(
        _refresh,
        503,
        {"error": "invalid_grant", "error_description": "Session not active"},
        SessionInvalidError,
        id="dead-session-under-5xx",
    ),
    pytest.param(
        _exchange,
        500,
        {"error": "invalid_grant", "error_description": "Code not valid"},
        AuthorizationCodeRejectedError,
        id="refused-code-under-5xx",
    ),
    pytest.param(
        _exchange,
        400,
        {"error": "invalid_grant", "error_description": ["Code not valid"]},
        AuthorizationCodeRejectedError,
        id="refused-code-with-a-list-description",
    ),
    pytest.param(
        _refresh,
        400,
        {"error": ["invalid_grant"], "error_description": "Session not active"},
        AuthenticationError,
        id="list-error-falls-back-to-the-status",
    ),
    pytest.param(
        _logout,
        502,
        {"error": {"code": "bad_gateway"}},
        ServerError,
        id="object-error-falls-back-to-the-status",
    ),
]


class TestTokenEndpointErrorCarriesTheStatus:
    """Every member the OAuth mapping returns says which status arrived.

    A ``5xx`` is a ``ServerError``, ``invalid_grant`` keeps its
    grant-specific member whatever the status, and any other error
    stays an ``AuthenticationError``.
    """

    @pytest.mark.parametrize(
        ("call", "status", "body", "expected"), _ENDPOINT_ERROR_CASES
    )
    def test_error_response_carries_the_endpoint_status(
        self,
        call: _EndpointCall,
        status: int,
        body: dict[str, object],
        expected: type[SmartbrokerApiError],
    ) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw)
        when(raw).post(...).thenReturn(httpx.Response(status, json=body))

        with pytest.raises(SmartbrokerApiError) as caught:
            call(oauth)

        assert caught.value.__class__ is expected
        assert caught.value.status_code == status

    @pytest.mark.asyncio()
    @pytest.mark.parametrize(
        ("call", "status", "body", "expected"), _ENDPOINT_ERROR_CASES
    )
    async def test_async_error_response_carries_the_endpoint_status(
        self,
        call: _EndpointCall,
        status: int,
        body: dict[str, object],
        expected: type[SmartbrokerApiError],
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = await authenticated_async_client(raw)
        when(raw).post(...).thenReturn(httpx.Response(status, json=body))

        with pytest.raises(SmartbrokerApiError) as caught:
            await call(oauth)

        assert caught.value.__class__ is expected
        assert caught.value.status_code == status

    def test_a_dead_session_exposes_the_status_beside_its_cause(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw)
        dead_session = {
            "error": "invalid_grant",
            "error_description": "Session not active",
        }
        when(raw).post(...).thenReturn(httpx.Response(400, json=dead_session))

        with pytest.raises(SessionInvalidError) as caught:
            oauth.refresh_access_token()

        assert caught.value.status_code == 400
        assert caught.value.cause is SessionInvalidCause.SERVER_SESSION_REVOKED


_SERVER_FAULTS = [
    pytest.param(
        503,
        b"<html><body>Down for maintenance</body></html>",
        {"content-type": "text/html"},
        id="html-maintenance-page",
    ),
    pytest.param(502, b"", {}, id="no-body"),
]


class TestTokenEndpointServerFault:
    """A token-endpoint 5xx is a server fault, not a refused credential.

    Every other endpoint raises ``ServerError`` for a ``5xx``; the token
    endpoint does too, so a caller can tell an outage from a dead
    session by class.
    """

    @pytest.mark.parametrize(("status", "content", "headers"), _SERVER_FAULTS)
    def test_refresh_server_fault_is_a_server_error(
        self, status: int, content: bytes, headers: dict[str, str]
    ) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw)
        when(raw).post(...).thenReturn(
            httpx.Response(status, content=content, headers=headers)
        )

        with pytest.raises(ServerError) as caught:
            oauth.refresh_access_token()

        assert caught.value.status_code == status
        assert str(caught.value) == f"HTTP {status}"

    @pytest.mark.asyncio()
    @pytest.mark.parametrize(("status", "content", "headers"), _SERVER_FAULTS)
    async def test_async_refresh_server_fault_is_a_server_error(
        self, status: int, content: bytes, headers: dict[str, str]
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = await authenticated_async_client(raw)
        when(raw).post(...).thenReturn(
            httpx.Response(status, content=content, headers=headers)
        )

        with pytest.raises(ServerError) as caught:
            await oauth.refresh_access_token()

        assert caught.value.status_code == status
        assert str(caught.value) == f"HTTP {status}"

    def test_server_fault_keeps_the_oauth_message(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw)
        when(raw).post(...).thenReturn(
            httpx.Response(
                503,
                json={
                    "error": "temporarily_unavailable",
                    "error_description": "maintenance",
                },
            )
        )

        with pytest.raises(ServerError) as caught:
            oauth.refresh_access_token()

        assert str(caught.value) == "temporarily_unavailable: maintenance"
        assert caught.value.status_code == 503


_SESSION_NOT_ACTIVE = {
    "error": "invalid_grant",
    "error_description": "Session not active",
}


class TestSessionInvalidCarriesTheServerWords:
    """The server's ``error: description`` travels apart from our recovery clause."""

    def test_sync_refresh_rejection_carries_the_server_message(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw)
        when(raw).post(...).thenReturn(httpx.Response(400, json=_SESSION_NOT_ACTIVE))

        with pytest.raises(SessionInvalidError) as caught:
            oauth.refresh_access_token()

        assert caught.value.server_message == "invalid_grant: Session not active"

    @pytest.mark.asyncio()
    async def test_async_refresh_rejection_carries_the_server_message(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = await authenticated_async_client(raw)
        when(raw).post(...).thenReturn(httpx.Response(400, json=_SESSION_NOT_ACTIVE))

        with pytest.raises(SessionInvalidError) as caught:
            await oauth.refresh_access_token()

        assert caught.value.server_message == "invalid_grant: Session not active"

    def test_a_directly_raised_error_has_no_server_message(self) -> None:
        error = SessionInvalidError("gone", cause=SessionInvalidCause.UNKNOWN)

        assert error.server_message is None


_UNUSABLE_DESCRIPTIONS = [
    pytest.param(["Session not active"], id="list"),
    pytest.param([], id="empty-list"),
]


class TestTokenEndpointFieldThatIsNoString:
    """An ``error`` or ``error_description`` that is no string counts as absent."""

    @pytest.mark.parametrize("description", _UNUSABLE_DESCRIPTIONS)
    def test_a_dead_session_keeps_its_class_without_a_description(
        self, description: list[str]
    ) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw)
        body = {"error": "invalid_grant", "error_description": description}
        when(raw).post(...).thenReturn(httpx.Response(400, json=body))

        with pytest.raises(SessionInvalidError) as caught:
            oauth.refresh_access_token()

        assert caught.value.cause is SessionInvalidCause.UNKNOWN
        assert caught.value.server_message == "invalid_grant"

    @pytest.mark.asyncio()
    @pytest.mark.parametrize("description", _UNUSABLE_DESCRIPTIONS)
    async def test_async_dead_session_keeps_its_class_without_a_description(
        self, description: list[str]
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = await authenticated_async_client(raw)
        body = {"error": "invalid_grant", "error_description": description}
        when(raw).post(...).thenReturn(httpx.Response(400, json=body))

        with pytest.raises(SessionInvalidError) as caught:
            await oauth.refresh_access_token()

        assert caught.value.cause is SessionInvalidCause.UNKNOWN
        assert caught.value.server_message == "invalid_grant"

    def test_the_description_stays_without_a_usable_error(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw)
        body = {"error": 7, "error_description": "Session not active"}
        when(raw).post(...).thenReturn(httpx.Response(400, json=body))

        with pytest.raises(AuthenticationError) as caught:
            oauth.refresh_access_token()

        assert str(caught.value) == "Session not active"

    @pytest.mark.asyncio()
    async def test_async_description_stays_without_a_usable_error(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = await authenticated_async_client(raw)
        body = {"error": 7, "error_description": "Session not active"}
        when(raw).post(...).thenReturn(httpx.Response(400, json=body))

        with pytest.raises(AuthenticationError) as caught:
            await oauth.refresh_access_token()

        assert str(caught.value) == "Session not active"


_DEPTH = 500_000
_DEEPLY_NESTED = (
    f'{{"error": "invalid_grant", "a": {"[" * _DEPTH}{"]" * _DEPTH}}}'.encode()
)
_DEEPLY_NESTED_CASES = [
    pytest.param(400, AuthenticationError, id="4xx"),
    pytest.param(503, ServerError, id="5xx"),
]


class TestTokenEndpointDeeplyNestedBody:
    """A body nested too deeply to decode leaves only the status to go by."""

    @pytest.mark.parametrize(("status", "expected"), _DEEPLY_NESTED_CASES)
    def test_the_status_decides_the_class(
        self, status: int, expected: type[SmartbrokerApiError]
    ) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw)
        when(raw).post(...).thenReturn(httpx.Response(status, content=_DEEPLY_NESTED))

        with pytest.raises(SmartbrokerApiError) as caught:
            oauth.refresh_access_token()

        assert caught.value.__class__ is expected
        assert caught.value.status_code == status

    @pytest.mark.asyncio()
    @pytest.mark.parametrize(("status", "expected"), _DEEPLY_NESTED_CASES)
    async def test_async_status_decides_the_class(
        self, status: int, expected: type[SmartbrokerApiError]
    ) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = await authenticated_async_client(raw)
        when(raw).post(...).thenReturn(httpx.Response(status, content=_DEEPLY_NESTED))

        with pytest.raises(SmartbrokerApiError) as caught:
            await oauth.refresh_access_token()

        assert caught.value.__class__ is expected
        assert caught.value.status_code == status
