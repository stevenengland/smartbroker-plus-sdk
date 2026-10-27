"""The OAuth client is the second egress point, and translates like the first."""

# Exercises internal OAuth layer; retains internal imports per public-surface exception rule (see issue #45).

from typing import cast

import httpx
import pytest
from mockito import mock, when

from smartbroker_plus_sdk import (
    AuthenticationError,
    AuthorizationCodeRejectedError,
    NetworkError,
    ServerError,
    SessionInvalidCause,
    SessionInvalidError,
    ValidationError,
)

from .conftest import (
    authenticated_async_client,
    authenticated_sync_client,
    make_async_oauth_client,
    make_oauth_client,
)

_CONNECT_FAILED = httpx.ConnectError("connect failed")
_READ_TIMED_OUT = httpx.ReadTimeout("read timed out")

# The token endpoint path, once redaction has had it. The realm is the
# customer-identifying part; the endpoint shape around it is not.
_REDACTED_TOKEN_PATH = "/realms/{id}/protocol/openid-connect/token"


def _offline_sync_client(failure: Exception) -> httpx.Client:
    raw = cast(httpx.Client, mock(httpx.Client))
    when(raw).post(...).thenRaise(failure)
    return raw


def _offline_async_client(failure: Exception) -> httpx.AsyncClient:
    raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
    when(raw).post(...).thenRaise(failure)
    return raw


class TestTokenEndpointUnreachable:
    """A login or a refresh that never reaches the authorization server."""

    def test_exchange_leaves_as_network_error(self) -> None:
        oauth = make_oauth_client(_offline_sync_client(_CONNECT_FAILED))

        with pytest.raises(NetworkError) as caught:
            oauth.exchange_authorization_code("code", "https://r.co", "v")

        assert caught.value.__cause__ is _CONNECT_FAILED

    def test_refresh_leaves_as_network_error(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw)
        when(raw).post(...).thenRaise(_READ_TIMED_OUT)

        with pytest.raises(NetworkError) as caught:
            oauth.refresh_access_token()

        assert caught.value.__cause__ is _READ_TIMED_OUT

    def test_logout_leaves_as_network_error(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw)
        when(raw).post(...).thenRaise(_CONNECT_FAILED)

        with pytest.raises(NetworkError) as caught:
            oauth.logout()

        assert caught.value.__cause__ is _CONNECT_FAILED

    @pytest.mark.asyncio()
    async def test_async_exchange_leaves_as_network_error(self) -> None:
        oauth = make_async_oauth_client(_offline_async_client(_CONNECT_FAILED))

        with pytest.raises(NetworkError) as caught:
            await oauth.exchange_authorization_code("code", "https://r.co", "v")

        assert caught.value.__cause__ is _CONNECT_FAILED

    @pytest.mark.asyncio()
    async def test_async_refresh_leaves_as_network_error(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = await authenticated_async_client(raw)
        when(raw).post(...).thenRaise(_READ_TIMED_OUT)

        with pytest.raises(NetworkError) as caught:
            await oauth.refresh_access_token()

        assert caught.value.__cause__ is _READ_TIMED_OUT

    @pytest.mark.asyncio()
    async def test_async_logout_leaves_as_network_error(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = await authenticated_async_client(raw)
        when(raw).post(...).thenRaise(_CONNECT_FAILED)

        with pytest.raises(NetworkError) as caught:
            await oauth.logout()

        assert caught.value.__cause__ is _CONNECT_FAILED


class TestTokenEndpointFailureMessage:
    """The message names the endpoint, never the realm it belongs to."""

    def test_names_the_redacted_endpoint(self) -> None:
        oauth = make_oauth_client(_offline_sync_client(_CONNECT_FAILED))

        with pytest.raises(NetworkError) as caught:
            oauth.exchange_authorization_code("code", "https://r.co", "v")

        message = str(caught.value)
        assert _REDACTED_TOKEN_PATH in message
        assert "/realms/test/" not in message

    def test_a_deterministic_failure_is_marked_unreplayable(self) -> None:
        """The OAuth client does not retry, but the flag must still be honest."""
        failure = httpx.UnsupportedProtocol("unsupported")
        oauth = make_oauth_client(_offline_sync_client(failure))

        with pytest.raises(NetworkError) as caught:
            oauth.exchange_authorization_code("code", "https://r.co", "v")

        assert caught.value.retryable is False


def _unread_error_response(status: int) -> httpx.Response:
    """An error response whose body was closed before anyone read it."""
    response = httpx.Response(
        status,
        content=iter([b'{"error": "invalid_grant"}']),
        request=httpx.Request("POST", "https://auth.test/token"),
    )
    response.close()
    return response


class TestUnreadErrorBody:
    """A body that was never read counts as absent, not as a crash.

    A client configured with a response hook closes the response on its
    way out, so the body is unrecoverable by the time the error is
    translated. Reading it then raises ``httpx.StreamError``, which is a
    ``RuntimeError`` and so escapes an ``except ValueError``.
    """

    def test_error_without_a_readable_body_still_maps(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).post(...).thenReturn(_unread_error_response(400))
        oauth = make_oauth_client(raw)

        with pytest.raises(AuthenticationError) as caught:
            oauth.exchange_authorization_code("code", "https://r.co", "v")

        assert str(caught.value) == "HTTP 400"

    @pytest.mark.asyncio()
    async def test_async_error_without_a_readable_body_still_maps(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).post(...).thenReturn(_unread_error_response(400))
        oauth = make_async_oauth_client(raw)

        with pytest.raises(AuthenticationError) as caught:
            await oauth.exchange_authorization_code("code", "https://r.co", "v")

        assert str(caught.value) == "HTTP 400"


def _status_error(status: int, body: object = None) -> httpx.HTTPStatusError:
    """What a caller's ``raise_for_status`` response hook raises."""
    request = httpx.Request("POST", "https://auth.test/token")
    if body is None:
        response = httpx.Response(status, content=iter([b"{}"]), request=request)
        response.close()
    else:
        response = httpx.Response(status, json=body, request=request)
    return httpx.HTTPStatusError(f"{status}", request=request, response=response)


_DEAD_SESSION = {"error": "invalid_grant", "error_description": "Session not active"}
_REFUSED_CODE = {"error": "invalid_grant", "error_description": "Code not valid"}


class TestCallerRaisesForStatus:
    """The token endpoint keeps its own grant-aware mapping.

    A caller-supplied client is handed to both the transport and the
    OAuth client (`_client.py:143,148`), so a `raise_for_status`
    response hook fires on the token endpoint too. Mapping that by
    status alone would answer a dead session with `ValidationError`,
    which is not an `AuthenticationError` and so silently disables the
    CLI's session-expired recovery.
    """

    def test_dead_session_still_maps_by_grant(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw)
        when(raw).post(...).thenRaise(_status_error(400, _DEAD_SESSION))

        with pytest.raises(SessionInvalidError) as caught:
            oauth.refresh_access_token()

        assert caught.value.cause is SessionInvalidCause.SERVER_SESSION_REVOKED

    def test_refused_code_still_maps_by_grant(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).post(...).thenRaise(_status_error(400, _REFUSED_CODE))
        oauth = make_oauth_client(raw)

        with pytest.raises(AuthorizationCodeRejectedError):
            oauth.exchange_authorization_code("code", "https://r.co", "v")

    def test_unreadable_body_keeps_the_authentication_family(self) -> None:
        """The message degrades to the status; the type is what matters."""
        raw = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw)
        when(raw).post(...).thenRaise(_status_error(400))

        with pytest.raises(AuthenticationError) as caught:
            oauth.refresh_access_token()

        assert not isinstance(caught.value, ValidationError)
        assert str(caught.value) == "HTTP 400"

    def test_logout_maps_without_a_grant(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw)
        when(raw).post(...).thenRaise(_status_error(400))

        with pytest.raises(AuthenticationError):
            oauth.logout()

    @pytest.mark.asyncio()
    async def test_async_dead_session_still_maps_by_grant(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = await authenticated_async_client(raw)
        when(raw).post(...).thenRaise(_status_error(400, _DEAD_SESSION))

        with pytest.raises(SessionInvalidError) as caught:
            await oauth.refresh_access_token()

        assert caught.value.cause is SessionInvalidCause.SERVER_SESSION_REVOKED

    @pytest.mark.asyncio()
    async def test_async_unreadable_body_keeps_the_authentication_family(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = await authenticated_async_client(raw)
        when(raw).post(...).thenRaise(_status_error(400))

        with pytest.raises(AuthenticationError) as caught:
            await oauth.refresh_access_token()

        assert not isinstance(caught.value, ValidationError)

    def test_unreadable_5xx_body_is_a_server_error(self) -> None:
        """The body is gone by the time the hook's error is translated."""
        raw = cast(httpx.Client, mock(httpx.Client))
        oauth = authenticated_sync_client(raw)
        when(raw).post(...).thenRaise(_status_error(503))

        with pytest.raises(ServerError) as caught:
            oauth.refresh_access_token()

        assert caught.value.status_code == 503
        assert str(caught.value) == "HTTP 503"

    @pytest.mark.asyncio()
    async def test_async_unreadable_5xx_body_is_a_server_error(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        oauth = await authenticated_async_client(raw)
        when(raw).post(...).thenRaise(_status_error(503))

        with pytest.raises(ServerError) as caught:
            await oauth.refresh_access_token()

        assert caught.value.status_code == 503
        assert str(caught.value) == "HTTP 503"

    def test_exchange_hook_5xx_is_a_server_error(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).post(...).thenRaise(_status_error(502))
        oauth = make_oauth_client(raw)

        with pytest.raises(ServerError) as caught:
            oauth.exchange_authorization_code("code", "https://r.co", "v")

        assert caught.value.status_code == 502

    @pytest.mark.asyncio()
    async def test_async_exchange_hook_5xx_is_a_server_error(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).post(...).thenRaise(_status_error(502))
        oauth = make_async_oauth_client(raw)

        with pytest.raises(ServerError) as caught:
            await oauth.exchange_authorization_code("code", "https://r.co", "v")

        assert caught.value.status_code == 502
