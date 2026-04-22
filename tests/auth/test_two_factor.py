"""Tests for 2FA token lifecycle management."""

# Exercises internal OAuth layer; retains internal imports per public-surface exception rule (see issue #45).

import asyncio
import time
from typing import TypeVar, Union, cast

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_api._auth._two_factor import (
    AsyncTwoFactorClient,
    TwoFactorClient,
)
from smartbroker_plus_api._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)
from smartbroker_plus_api import ApprovalRequiredError, Token, TokenStatus
from smartbroker_plus_api.exceptions import (
    AuthenticationError,
    AuthorizationError,
    NotFoundError,
    ServerError,
    SmartbrokerApiError,
    TwoFactorError,
)

ResultT = TypeVar("ResultT")

TOKEN_SERVICE_BASE = "/token-service/api/v1"

_SAMPLE_TOKEN_ID = "64aedd1b-0fbb-4304-83cb-f4bbb43e5d4d"
_SAMPLE_DEVICE_ID = "aaaa1111-2222-3333-4444-bbbb5555cccc"


def _sample_token_json() -> dict[str, object]:
    """Standard pending token response from the token-service."""
    return {
        "id": _SAMPLE_TOKEN_ID,
        "profileId": "22d69f9f-1705-4010-9f48-b0e7e4c9bae8",
        "status": "PENDING",
        "iat": 1727798768,
        "exp": 1727800568,
    }


def _approved_token_json() -> dict[str, object]:
    """Approved token response from the token-service."""
    return {**_sample_token_json(), "status": "APPROVED"}


def _future_pending_json() -> dict[str, object]:
    """Pending token with far-future expiry (safe for polling tests)."""
    return {**_sample_token_json(), "exp": int(time.time()) + 600}


def _approval_required_json() -> dict[str, object]:
    """HTTP 418 response body from the token-service."""
    return {
        "token": {**_sample_token_json()},
        "transactionId": "txn-uuid-123",
    }


def _async_future(value: ResultT) -> "asyncio.Future[ResultT]":
    """Wrap a value in a resolved asyncio.Future."""
    future: asyncio.Future[ResultT] = asyncio.Future()
    future.set_result(value)
    return future


def _make_sync_client(http: HttpTransport, base_url: str = "") -> TwoFactorClient:
    return TwoFactorClient(
        http=http,
        token_service_base=TOKEN_SERVICE_BASE,
        base_url=base_url,
    )


def _make_async_client(
    http: AsyncHttpTransport, base_url: str = ""
) -> AsyncTwoFactorClient:
    return AsyncTwoFactorClient(
        http=http,
        token_service_base=TOKEN_SERVICE_BASE,
        base_url=base_url,
    )


SyncOrAsync = Union[TwoFactorClient, AsyncTwoFactorClient]


# ── create_token ─────────────────────────────────────────────────


class TestCreateToken:
    """create_token creates a 2FA token via POST to token-service."""

    def test_returns_token_model(self) -> None:
        http = cast(HttpTransport, mock(HttpTransport))
        when(http).request_raw("POST", ...).thenReturn(
            httpx.Response(200, json=_sample_token_json()),
        )
        client = _make_sync_client(http)
        token = client.create_token(bearer_token="access_123")
        assert isinstance(token, Token)
        assert token.id == _SAMPLE_TOKEN_ID
        assert token.status == TokenStatus.PENDING

    @pytest.mark.asyncio()
    async def test_async_returns_token_model(self) -> None:
        http = cast(AsyncHttpTransport, mock(AsyncHttpTransport))
        when(http).request_raw("POST", ...).thenReturn(
            _async_future(httpx.Response(200, json=_sample_token_json())),
        )
        client = _make_async_client(http)
        token = await client.create_token(bearer_token="access_123")
        assert isinstance(token, Token)
        assert token.id == _SAMPLE_TOKEN_ID
        assert token.status == TokenStatus.PENDING

    def test_passes_device_id_header(self) -> None:
        http = cast(HttpTransport, mock(HttpTransport))
        when(http).request_raw("POST", ...).thenReturn(
            httpx.Response(200, json=_sample_token_json()),
        )
        client = _make_sync_client(http)
        token = client.create_token(
            bearer_token="access_123",
            device_id=_SAMPLE_DEVICE_ID,
        )
        assert isinstance(token, Token)

    def test_returns_approval_required_on_418(self) -> None:
        http = cast(HttpTransport, mock(HttpTransport))
        when(http).request_raw("POST", ...).thenReturn(
            httpx.Response(418, json=_approval_required_json()),
        )
        client = _make_sync_client(http)
        result = client.create_token(
            bearer_token="access_123",
            device_id=_SAMPLE_DEVICE_ID,
        )
        assert isinstance(result, ApprovalRequiredError)
        assert result.transaction_id == "txn-uuid-123"

    @pytest.mark.asyncio()
    async def test_async_returns_approval_required_on_418(self) -> None:
        http = cast(AsyncHttpTransport, mock(AsyncHttpTransport))
        when(http).request_raw("POST", ...).thenReturn(
            _async_future(httpx.Response(418, json=_approval_required_json())),
        )
        client = _make_async_client(http)
        result = await client.create_token(
            bearer_token="access_123",
            device_id=_SAMPLE_DEVICE_ID,
        )
        assert isinstance(result, ApprovalRequiredError)

    @pytest.mark.parametrize(
        ("status_code", "exc_class"),
        [
            (401, AuthenticationError),
            (403, AuthorizationError),
            (500, ServerError),
        ],
        ids=["401-authn", "403-authz", "500-server"],
    )
    def test_raises_on_http_error(
        self,
        status_code: int,
        exc_class: type[SmartbrokerApiError],
    ) -> None:
        http = cast(HttpTransport, mock(HttpTransport))
        when(http).request_raw("POST", ...).thenReturn(httpx.Response(status_code))
        client = _make_sync_client(http)
        with pytest.raises(exc_class):
            client.create_token(bearer_token="access_123")

    @pytest.mark.parametrize(
        ("status_code", "exc_class"),
        [
            (401, AuthenticationError),
            (403, AuthorizationError),
            (500, ServerError),
        ],
        ids=["401-authn", "403-authz", "500-server"],
    )
    @pytest.mark.asyncio()
    async def test_async_raises_on_http_error(
        self,
        status_code: int,
        exc_class: type[SmartbrokerApiError],
    ) -> None:
        http = cast(AsyncHttpTransport, mock(AsyncHttpTransport))
        when(http).request_raw("POST", ...).thenReturn(
            _async_future(httpx.Response(status_code)),
        )
        client = _make_async_client(http)
        with pytest.raises(exc_class):
            await client.create_token(bearer_token="access_123")

    def test_error_response_preserves_problem_detail(self) -> None:
        http = cast(HttpTransport, mock(HttpTransport))
        problem_body = {
            "status": 400,
            "title": "Token error",
            "properties": {"messageKey": "UNKNOWN_TOKEN_ERROR"},
        }
        when(http).request_raw("POST", ...).thenReturn(
            httpx.Response(400, json=problem_body),
        )
        client = _make_sync_client(http)
        with pytest.raises(SmartbrokerApiError) as exc_info:
            client.create_token(bearer_token="access_123")
        assert exc_info.value.problem_detail is not None

    @pytest.mark.asyncio()
    async def test_async_error_response_preserves_problem_detail(self) -> None:
        http = cast(AsyncHttpTransport, mock(AsyncHttpTransport))
        problem_body = {
            "status": 400,
            "title": "Token error",
            "properties": {"messageKey": "UNKNOWN_TOKEN_ERROR"},
        }
        when(http).request_raw("POST", ...).thenReturn(
            _async_future(httpx.Response(400, json=problem_body)),
        )
        client = _make_async_client(http)
        with pytest.raises(SmartbrokerApiError) as exc_info:
            await client.create_token(bearer_token="access_123")
        assert exc_info.value.problem_detail is not None


# ── get_token_status ─────────────────────────────────────────────


class TestGetTokenStatus:
    """get_token_status polls status via GET /{tokenId}/status."""

    @pytest.mark.parametrize(
        "status_value",
        ["APPROVED", "PENDING"],
        ids=["approved", "pending"],
    )
    def test_returns_status(self, status_value: str) -> None:
        http = cast(HttpTransport, mock(HttpTransport))
        when(http).request_raw("GET", ...).thenReturn(
            httpx.Response(200, json={"status": status_value}),
        )
        client = _make_sync_client(http)
        status = client.get_token_status(
            token_id="tok-1",
            bearer_token="access_123",
        )
        assert status == TokenStatus(status_value)

    @pytest.mark.asyncio()
    async def test_async_returns_status(self) -> None:
        http = cast(AsyncHttpTransport, mock(AsyncHttpTransport))
        when(http).request_raw("GET", ...).thenReturn(
            _async_future(httpx.Response(200, json={"status": "APPROVED"})),
        )
        client = _make_async_client(http)
        status = await client.get_token_status(
            token_id="tok-1",
            bearer_token="access_123",
        )
        assert status == TokenStatus.APPROVED

    @pytest.mark.parametrize(
        ("status_code", "exc_class"),
        [
            (401, AuthenticationError),
            (403, AuthorizationError),
            (500, ServerError),
        ],
        ids=["401-authn", "403-authz", "500-server"],
    )
    def test_raises_on_http_error(
        self,
        status_code: int,
        exc_class: type[SmartbrokerApiError],
    ) -> None:
        http = cast(HttpTransport, mock(HttpTransport))
        when(http).request_raw("GET", ...).thenReturn(httpx.Response(status_code))
        client = _make_sync_client(http)
        with pytest.raises(exc_class):
            client.get_token_status(
                token_id="tok-1",
                bearer_token="access_123",
            )


# ── refresh_token ────────────────────────────────────────────────


class TestRefreshToken:
    """refresh_token exchanges an approved token for a new one via PATCH."""

    def test_returns_new_token(self) -> None:
        http = cast(HttpTransport, mock(HttpTransport))
        new_token_json = {**_approved_token_json(), "id": "tok-new"}
        when(http).request_raw("PATCH", ...).thenReturn(
            httpx.Response(200, json=new_token_json),
        )
        client = _make_sync_client(http)
        token = client.refresh_token(
            token_id="tok-old",
            bearer_token="access_123",
        )
        assert token.id == "tok-new"

    @pytest.mark.asyncio()
    async def test_async_returns_new_token(self) -> None:
        http = cast(AsyncHttpTransport, mock(AsyncHttpTransport))
        new_token_json = {**_approved_token_json(), "id": "tok-new"}
        when(http).request_raw("PATCH", ...).thenReturn(
            _async_future(httpx.Response(200, json=new_token_json)),
        )
        client = _make_async_client(http)
        token = await client.refresh_token(
            token_id="tok-old",
            bearer_token="access_123",
        )
        assert token.id == "tok-new"

    def test_passes_device_id_header(self) -> None:
        http = cast(HttpTransport, mock(HttpTransport))
        new_token_json = {**_approved_token_json(), "id": "tok-new"}
        when(http).request_raw("PATCH", ...).thenReturn(
            httpx.Response(200, json=new_token_json),
        )
        client = _make_sync_client(http)
        token = client.refresh_token(
            token_id="tok-old",
            bearer_token="access_123",
            device_id=_SAMPLE_DEVICE_ID,
        )
        assert token.id == "tok-new"

    @pytest.mark.parametrize(
        ("status_code", "exc_class"),
        [
            (401, AuthenticationError),
            (403, AuthorizationError),
            (404, NotFoundError),
            (500, ServerError),
        ],
        ids=["401-authn", "403-authz", "404-not-found", "500-server"],
    )
    def test_raises_on_http_error(
        self,
        status_code: int,
        exc_class: type[SmartbrokerApiError],
    ) -> None:
        http = cast(HttpTransport, mock(HttpTransport))
        when(http).request_raw("PATCH", ...).thenReturn(httpx.Response(status_code))
        client = _make_sync_client(http)
        with pytest.raises(exc_class):
            client.refresh_token(
                token_id="tok-old",
                bearer_token="access_123",
            )


# ── invalidate_token ─────────────────────────────────────────────


class TestInvalidateToken:
    """invalidate_token sends DELETE to remove an approved token."""

    def test_returns_none(self) -> None:
        http = cast(HttpTransport, mock(HttpTransport))
        when(http).request_raw("DELETE", ...).thenReturn(httpx.Response(202))
        client = _make_sync_client(http)
        client.invalidate_token(
            token_id="tok-1",
            bearer_token="access_123",
        )

    @pytest.mark.asyncio()
    async def test_async_returns_none(self) -> None:
        http = cast(AsyncHttpTransport, mock(AsyncHttpTransport))
        when(http).request_raw("DELETE", ...).thenReturn(
            _async_future(httpx.Response(202)),
        )
        client = _make_async_client(http)
        await client.invalidate_token(
            token_id="tok-1",
            bearer_token="access_123",
        )

    @pytest.mark.parametrize(
        ("status_code", "exc_class"),
        [
            (401, AuthenticationError),
            (403, AuthorizationError),
            (500, ServerError),
        ],
        ids=["401-authn", "403-authz", "500-server"],
    )
    def test_raises_on_http_error(
        self,
        status_code: int,
        exc_class: type[SmartbrokerApiError],
    ) -> None:
        http = cast(HttpTransport, mock(HttpTransport))
        when(http).request_raw("DELETE", ...).thenReturn(httpx.Response(status_code))
        client = _make_sync_client(http)
        with pytest.raises(exc_class):
            client.invalidate_token(
                token_id="tok-1",
                bearer_token="access_123",
            )


# ── acquire_approved_token ───────────────────────────────────────


class TestAcquireApprovedToken:
    """acquire_approved_token creates, polls, and returns approved token ID."""

    def test_returns_token_id_on_immediate_approval(self) -> None:
        http = cast(HttpTransport, mock(HttpTransport))
        when(http).request_raw("POST", ...).thenReturn(
            httpx.Response(200, json=_future_pending_json()),
        )
        when(http).request_raw("GET", ...).thenReturn(
            httpx.Response(200, json={"status": "APPROVED"}),
        )
        client = _make_sync_client(http)
        approved_id = client.acquire_approved_token(
            bearer_token="access_123",
            poll_interval=0.01,
        )
        assert approved_id == _SAMPLE_TOKEN_ID

    def test_polls_until_approved(self) -> None:
        http = cast(HttpTransport, mock(HttpTransport))
        when(http).request_raw("POST", ...).thenReturn(
            httpx.Response(200, json=_future_pending_json()),
        )
        when(http).request_raw("GET", ...).thenReturn(
            httpx.Response(200, json={"status": "PENDING"}),
        ).thenReturn(
            httpx.Response(200, json={"status": "PENDING"}),
        ).thenReturn(
            httpx.Response(200, json={"status": "APPROVED"}),
        )
        client = _make_sync_client(http)
        approved_id = client.acquire_approved_token(
            bearer_token="access_123",
            poll_interval=0.01,
        )
        assert approved_id == _SAMPLE_TOKEN_ID

    def test_raises_on_rejection(self) -> None:
        http = cast(HttpTransport, mock(HttpTransport))
        when(http).request_raw("POST", ...).thenReturn(
            httpx.Response(200, json=_future_pending_json()),
        )
        when(http).request_raw("GET", ...).thenReturn(
            httpx.Response(200, json={"status": "INVALIDATED"}),
        )
        client = _make_sync_client(http)
        with pytest.raises(TwoFactorError, match="rejected"):
            client.acquire_approved_token(
                bearer_token="access_123",
                poll_interval=0.01,
            )

    def test_raises_on_token_expiry(self) -> None:
        http = cast(HttpTransport, mock(HttpTransport))
        expired_json = {**_sample_token_json(), "exp": int(time.time()) - 10}
        when(http).request_raw("POST", ...).thenReturn(
            httpx.Response(200, json=expired_json),
        )
        client = _make_sync_client(http)
        with pytest.raises(TwoFactorError, match="expired"):
            client.acquire_approved_token(
                bearer_token="access_123",
                poll_interval=0.01,
            )

    def test_raises_on_timeout(self) -> None:
        http = cast(HttpTransport, mock(HttpTransport))
        when(http).request_raw("POST", ...).thenReturn(
            httpx.Response(200, json=_future_pending_json()),
        )
        when(http).request_raw("GET", ...).thenReturn(
            httpx.Response(200, json={"status": "PENDING"}),
        )
        client = _make_sync_client(http)
        with pytest.raises(TwoFactorError, match="timed out"):
            client.acquire_approved_token(
                bearer_token="access_123",
                poll_interval=0.01,
                timeout=0.02,
            )

    def test_raises_on_missing_token_id(self) -> None:
        http = cast(HttpTransport, mock(HttpTransport))
        no_id_json = {
            key: val for key, val in _future_pending_json().items() if key != "id"
        }
        when(http).request_raw("POST", ...).thenReturn(
            httpx.Response(200, json=no_id_json),
        )
        client = _make_sync_client(http)
        with pytest.raises(TwoFactorError, match="no token ID"):
            client.acquire_approved_token(
                bearer_token="access_123",
                poll_interval=0.01,
            )

    @pytest.mark.parametrize(
        ("interval", "tout", "match"),
        [
            (-1, 10, "poll_interval must be positive"),
            (0, 10, "poll_interval must be positive"),
            (1, -1, "timeout must be positive"),
            (1, 0, "timeout must be positive"),
        ],
        ids=["negative-interval", "zero-interval", "negative-timeout", "zero-timeout"],
    )
    def test_raises_on_invalid_args(
        self,
        interval: float,
        tout: float,
        match: str,
    ) -> None:
        http = cast(HttpTransport, mock(HttpTransport))
        client = _make_sync_client(http)
        with pytest.raises(TwoFactorError, match=match):
            client.acquire_approved_token(
                bearer_token="access_123",
                poll_interval=interval,
                timeout=tout,
            )

    def test_raises_on_418_during_acquire(self) -> None:
        http = cast(HttpTransport, mock(HttpTransport))
        when(http).request_raw("POST", ...).thenReturn(
            httpx.Response(418, json=_approval_required_json()),
        )
        client = _make_sync_client(http)
        with pytest.raises(TwoFactorError, match="requires approval"):
            client.acquire_approved_token(
                bearer_token="access_123",
                poll_interval=0.01,
            )

    # ── Async variants ───────────────────────────────────────────

    @pytest.mark.asyncio()
    async def test_async_returns_token_id_on_approval(self) -> None:
        http = cast(AsyncHttpTransport, mock(AsyncHttpTransport))
        when(http).request_raw("POST", ...).thenReturn(
            _async_future(httpx.Response(200, json=_future_pending_json())),
        )
        when(http).request_raw("GET", ...).thenReturn(
            _async_future(httpx.Response(200, json={"status": "APPROVED"})),
        )
        client = _make_async_client(http)
        approved_id = await client.acquire_approved_token(
            bearer_token="access_123",
            poll_interval=0.01,
        )
        assert approved_id == _SAMPLE_TOKEN_ID

    @pytest.mark.asyncio()
    async def test_async_polls_until_approved(self) -> None:
        http = cast(AsyncHttpTransport, mock(AsyncHttpTransport))
        when(http).request_raw("POST", ...).thenReturn(
            _async_future(httpx.Response(200, json=_future_pending_json())),
        )
        when(http).request_raw("GET", ...).thenReturn(
            _async_future(httpx.Response(200, json={"status": "PENDING"})),
        ).thenReturn(
            _async_future(httpx.Response(200, json={"status": "PENDING"})),
        ).thenReturn(
            _async_future(httpx.Response(200, json={"status": "APPROVED"})),
        )
        client = _make_async_client(http)
        approved_id = await client.acquire_approved_token(
            bearer_token="access_123",
            poll_interval=0.01,
        )
        assert approved_id == _SAMPLE_TOKEN_ID

    @pytest.mark.asyncio()
    async def test_async_raises_on_rejection(self) -> None:
        http = cast(AsyncHttpTransport, mock(AsyncHttpTransport))
        when(http).request_raw("POST", ...).thenReturn(
            _async_future(httpx.Response(200, json=_future_pending_json())),
        )
        when(http).request_raw("GET", ...).thenReturn(
            _async_future(httpx.Response(200, json={"status": "INVALIDATED"})),
        )
        client = _make_async_client(http)
        with pytest.raises(TwoFactorError, match="rejected"):
            await client.acquire_approved_token(
                bearer_token="access_123",
                poll_interval=0.01,
            )

    @pytest.mark.asyncio()
    async def test_async_raises_on_token_expiry(self) -> None:
        http = cast(AsyncHttpTransport, mock(AsyncHttpTransport))
        expired_json = {**_sample_token_json(), "exp": int(time.time()) - 10}
        when(http).request_raw("POST", ...).thenReturn(
            _async_future(httpx.Response(200, json=expired_json)),
        )
        client = _make_async_client(http)
        with pytest.raises(TwoFactorError, match="expired"):
            await client.acquire_approved_token(
                bearer_token="access_123",
                poll_interval=0.01,
            )

    @pytest.mark.asyncio()
    async def test_async_raises_on_timeout(self) -> None:
        http = cast(AsyncHttpTransport, mock(AsyncHttpTransport))
        when(http).request_raw("POST", ...).thenReturn(
            _async_future(httpx.Response(200, json=_future_pending_json())),
        )
        when(http).request_raw("GET", ...).thenReturn(
            _async_future(httpx.Response(200, json={"status": "PENDING"})),
        )
        client = _make_async_client(http)
        with pytest.raises(TwoFactorError, match="timed out"):
            await client.acquire_approved_token(
                bearer_token="access_123",
                poll_interval=0.01,
                timeout=0.02,
            )

    @pytest.mark.asyncio()
    async def test_async_raises_on_missing_token_id(self) -> None:
        http = cast(AsyncHttpTransport, mock(AsyncHttpTransport))
        no_id_json = {
            key: val for key, val in _future_pending_json().items() if key != "id"
        }
        when(http).request_raw("POST", ...).thenReturn(
            _async_future(httpx.Response(200, json=no_id_json)),
        )
        client = _make_async_client(http)
        with pytest.raises(TwoFactorError, match="no token ID"):
            await client.acquire_approved_token(
                bearer_token="access_123",
                poll_interval=0.01,
            )

    @pytest.mark.asyncio()
    async def test_async_raises_on_418_during_acquire(self) -> None:
        http = cast(AsyncHttpTransport, mock(AsyncHttpTransport))
        when(http).request_raw("POST", ...).thenReturn(
            _async_future(httpx.Response(418, json=_approval_required_json())),
        )
        client = _make_async_client(http)
        with pytest.raises(TwoFactorError, match="requires approval"):
            await client.acquire_approved_token(
                bearer_token="access_123",
                poll_interval=0.01,
            )


# ── get_token ────────────────────────────────────────────────────

_BASE_URL = "https://api.example.com"
_GET_TOKEN_URL = f"{_BASE_URL}{TOKEN_SERVICE_BASE}/{_SAMPLE_TOKEN_ID}"
_TOKEN_INFO_URL = f"{_BASE_URL}{TOKEN_SERVICE_BASE}/token-info"


class TestGetToken:
    """get_token fetches a token by ID from GET /{tokenId}."""

    def test_returns_token_on_200(self) -> None:
        http = cast(HttpTransport, mock(HttpTransport))
        when(http).request(...).thenReturn(Token.model_validate(_sample_token_json()))
        client = _make_sync_client(http, base_url=_BASE_URL)
        token = client.get_token(token_id=_SAMPLE_TOKEN_ID, bearer_token="tok")
        assert isinstance(token, Token)
        assert token.id == _SAMPLE_TOKEN_ID

    def test_returns_none_on_404(self) -> None:
        http = cast(HttpTransport, mock(HttpTransport))
        when(http).request(...).thenRaise(NotFoundError("not found"))
        client = _make_sync_client(http, base_url=_BASE_URL)
        result = client.get_token(token_id=_SAMPLE_TOKEN_ID, bearer_token="tok")
        assert result is None

    def test_raises_on_403(self) -> None:
        http = cast(HttpTransport, mock(HttpTransport))
        when(http).request(...).thenRaise(AuthorizationError("forbidden"))
        client = _make_sync_client(http, base_url=_BASE_URL)
        with pytest.raises(AuthorizationError):
            client.get_token(token_id=_SAMPLE_TOKEN_ID, bearer_token="tok")

    @pytest.mark.asyncio()
    async def test_async_returns_token_on_200(self) -> None:
        http = cast(AsyncHttpTransport, mock(AsyncHttpTransport))
        when(http).request(...).thenReturn(
            _async_future(Token.model_validate(_sample_token_json())),
        )
        client = _make_async_client(http, base_url=_BASE_URL)
        token = await client.get_token(token_id=_SAMPLE_TOKEN_ID, bearer_token="tok")
        assert isinstance(token, Token)
        assert token.id == _SAMPLE_TOKEN_ID

    @pytest.mark.asyncio()
    async def test_async_returns_none_on_404(self) -> None:
        http = cast(AsyncHttpTransport, mock(AsyncHttpTransport))
        when(http).request(...).thenRaise(NotFoundError("not found"))
        client = _make_async_client(http, base_url=_BASE_URL)
        result = await client.get_token(token_id=_SAMPLE_TOKEN_ID, bearer_token="tok")
        assert result is None

    def test_calls_correct_url_and_headers(self) -> None:
        http = cast(HttpTransport, mock(HttpTransport))
        when(http).request(...).thenReturn(Token.model_validate(_sample_token_json()))
        client = _make_sync_client(http, base_url=_BASE_URL)
        client.get_token(token_id=_SAMPLE_TOKEN_ID, bearer_token="tok")
        verify(http).request(
            "GET",
            _GET_TOKEN_URL,
            response_model=Token,
            headers={"Authorization": "Bearer tok"},
        )

    @pytest.mark.asyncio()
    async def test_async_calls_correct_url_and_headers(self) -> None:
        http = cast(AsyncHttpTransport, mock(AsyncHttpTransport))
        when(http).request(...).thenReturn(
            _async_future(Token.model_validate(_sample_token_json())),
        )
        client = _make_async_client(http, base_url=_BASE_URL)
        await client.get_token(token_id=_SAMPLE_TOKEN_ID, bearer_token="tok")
        verify(http).request(
            "GET",
            _GET_TOKEN_URL,
            response_model=Token,
            headers={"Authorization": "Bearer tok"},
        )

    def test_raises_validation_error_on_unsafe_token_id(self) -> None:
        http = cast(HttpTransport, mock(HttpTransport))
        client = _make_sync_client(http, base_url=_BASE_URL)
        with pytest.raises(ValueError):
            client.get_token(token_id="../../../etc/passwd", bearer_token="tok")


# ── is_token_valid ───────────────────────────────────────────────


class TestIsTokenValid:
    """is_token_valid checks X-2FA-TOKEN validity via GET /token-info."""

    @pytest.mark.parametrize(
        ("status_code", "expected"),
        [
            pytest.param(200, True, id="200-true"),
            pytest.param(401, False, id="401-false"),
        ],
    )
    def test_sync_bool_response(self, status_code: int, expected: bool) -> None:
        http = cast(HttpTransport, mock(HttpTransport))
        when(http).request_raw("GET", ...).thenReturn(httpx.Response(status_code))
        client = _make_sync_client(http, base_url=_BASE_URL)
        assert client.is_token_valid("2fa-tok", "bearer-tok") is expected

    @pytest.mark.parametrize(
        ("status_code", "exc_class"),
        [
            pytest.param(403, AuthorizationError, id="403-authz"),
            pytest.param(500, ServerError, id="500-server"),
        ],
    )
    def test_sync_raises_on_error(
        self, status_code: int, exc_class: type[SmartbrokerApiError]
    ) -> None:
        http = cast(HttpTransport, mock(HttpTransport))
        when(http).request_raw("GET", ...).thenReturn(httpx.Response(status_code))
        client = _make_sync_client(http, base_url=_BASE_URL)
        with pytest.raises(exc_class):
            client.is_token_valid("2fa-tok", "bearer-tok")

    @pytest.mark.parametrize(
        ("status_code", "expected"),
        [
            pytest.param(200, True, id="200-true"),
            pytest.param(401, False, id="401-false"),
        ],
    )
    @pytest.mark.asyncio()
    async def test_async_bool_response(self, status_code: int, expected: bool) -> None:
        http = cast(AsyncHttpTransport, mock(AsyncHttpTransport))
        when(http).request_raw("GET", ...).thenReturn(
            _async_future(httpx.Response(status_code))
        )
        client = _make_async_client(http, base_url=_BASE_URL)
        assert await client.is_token_valid("2fa-tok", "bearer-tok") is expected

    def test_calls_correct_url_and_headers(self) -> None:
        http = cast(HttpTransport, mock(HttpTransport))
        when(http).request_raw("GET", ...).thenReturn(httpx.Response(200))
        client = _make_sync_client(http, base_url=_BASE_URL)
        client.is_token_valid("2fa-tok", "bearer-tok")
        verify(http).request_raw(
            "GET",
            _TOKEN_INFO_URL,
            headers={
                "Authorization": "Bearer bearer-tok",
                "X-2FA-TOKEN": "2fa-tok",
            },
        )

    @pytest.mark.asyncio()
    async def test_async_calls_correct_url_and_headers(self) -> None:
        http = cast(AsyncHttpTransport, mock(AsyncHttpTransport))
        when(http).request_raw("GET", ...).thenReturn(
            _async_future(httpx.Response(200))
        )
        client = _make_async_client(http, base_url=_BASE_URL)
        await client.is_token_valid("2fa-tok", "bearer-tok")
        verify(http).request_raw(
            "GET",
            _TOKEN_INFO_URL,
            headers={
                "Authorization": "Bearer bearer-tok",
                "X-2FA-TOKEN": "2fa-tok",
            },
        )
