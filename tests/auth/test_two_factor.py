"""Tests for 2FA token lifecycle management."""

import asyncio
import time
from types import MappingProxyType
from typing import Final, TypeVar, Union, cast

import httpx
import pytest
from mockito import mock, verify, when

from smartbroker_plus_api._auth._two_factor import (
    AsyncTwoFactorClient,
    TwoFactorClient,
)
from smartbroker_plus_api.exceptions import (
    AuthenticationError,
    AuthorizationError,
    NotFoundError,
    ServerError,
    SmartbrokerApiError,
    TwoFactorError,
)
from smartbroker_plus_api._models._auth import (
    ApprovalRequiredError,
    Token,
    TokenStatus,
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


def _make_sync_client(raw: httpx.Client) -> TwoFactorClient:
    return TwoFactorClient(
        client=raw,
        token_service_base=TOKEN_SERVICE_BASE,
    )


def _make_async_client(raw: httpx.AsyncClient) -> AsyncTwoFactorClient:
    return AsyncTwoFactorClient(
        client=raw,
        token_service_base=TOKEN_SERVICE_BASE,
    )


SyncOrAsync = Union[TwoFactorClient, AsyncTwoFactorClient]


# ── create_token ─────────────────────────────────────────────────


class TestCreateToken:
    """create_token creates a 2FA token via POST to token-service."""

    def test_returns_token_model(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).post(...).thenReturn(
            httpx.Response(200, json=_sample_token_json()),
        )
        client = _make_sync_client(raw)
        token = client.create_token(bearer_token="access_123")
        assert isinstance(token, Token)
        assert token.id == _SAMPLE_TOKEN_ID
        assert token.status == TokenStatus.PENDING

    @pytest.mark.asyncio()
    async def test_async_returns_token_model(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).post(...).thenReturn(
            _async_future(httpx.Response(200, json=_sample_token_json())),
        )
        client = _make_async_client(raw)
        token = await client.create_token(bearer_token="access_123")
        assert isinstance(token, Token)
        assert token.id == _SAMPLE_TOKEN_ID
        assert token.status == TokenStatus.PENDING

    def test_passes_device_id_header(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).post(...).thenReturn(
            httpx.Response(200, json=_sample_token_json()),
        )
        client = _make_sync_client(raw)
        token = client.create_token(
            bearer_token="access_123",
            device_id=_SAMPLE_DEVICE_ID,
        )
        assert isinstance(token, Token)

    def test_returns_approval_required_on_418(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).post(...).thenReturn(
            httpx.Response(418, json=_approval_required_json()),
        )
        client = _make_sync_client(raw)
        result = client.create_token(
            bearer_token="access_123",
            device_id=_SAMPLE_DEVICE_ID,
        )
        assert isinstance(result, ApprovalRequiredError)
        assert result.transaction_id == "txn-uuid-123"

    @pytest.mark.asyncio()
    async def test_async_returns_approval_required_on_418(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).post(...).thenReturn(
            _async_future(httpx.Response(418, json=_approval_required_json())),
        )
        client = _make_async_client(raw)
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
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).post(...).thenReturn(httpx.Response(status_code))
        client = _make_sync_client(raw)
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
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).post(...).thenReturn(
            _async_future(httpx.Response(status_code)),
        )
        client = _make_async_client(raw)
        with pytest.raises(exc_class):
            await client.create_token(bearer_token="access_123")


# ── get_token_status ─────────────────────────────────────────────


class TestGetTokenStatus:
    """get_token_status polls status via GET /{tokenId}/status."""

    @pytest.mark.parametrize(
        "status_value",
        ["APPROVED", "PENDING"],
        ids=["approved", "pending"],
    )
    def test_returns_status(self, status_value: str) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).get(...).thenReturn(
            httpx.Response(200, json={"status": status_value}),
        )
        client = _make_sync_client(raw)
        status = client.get_token_status(
            token_id="tok-1",
            bearer_token="access_123",
        )
        assert status == TokenStatus(status_value)

    @pytest.mark.asyncio()
    async def test_async_returns_status(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).get(...).thenReturn(
            _async_future(httpx.Response(200, json={"status": "APPROVED"})),
        )
        client = _make_async_client(raw)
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
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).get(...).thenReturn(httpx.Response(status_code))
        client = _make_sync_client(raw)
        with pytest.raises(exc_class):
            client.get_token_status(
                token_id="tok-1",
                bearer_token="access_123",
            )


# ── refresh_token ────────────────────────────────────────────────


class TestRefreshToken:
    """refresh_token exchanges an approved token for a new one via PATCH."""

    def test_returns_new_token(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        new_token_json = {**_approved_token_json(), "id": "tok-new"}
        when(raw).patch(...).thenReturn(
            httpx.Response(200, json=new_token_json),
        )
        client = _make_sync_client(raw)
        token = client.refresh_token(
            token_id="tok-old",
            bearer_token="access_123",
        )
        assert token.id == "tok-new"

    @pytest.mark.asyncio()
    async def test_async_returns_new_token(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        new_token_json = {**_approved_token_json(), "id": "tok-new"}
        when(raw).patch(...).thenReturn(
            _async_future(httpx.Response(200, json=new_token_json)),
        )
        client = _make_async_client(raw)
        token = await client.refresh_token(
            token_id="tok-old",
            bearer_token="access_123",
        )
        assert token.id == "tok-new"

    def test_passes_device_id_header(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        new_token_json = {**_approved_token_json(), "id": "tok-new"}
        when(raw).patch(...).thenReturn(
            httpx.Response(200, json=new_token_json),
        )
        client = _make_sync_client(raw)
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
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).patch(...).thenReturn(httpx.Response(status_code))
        client = _make_sync_client(raw)
        with pytest.raises(exc_class):
            client.refresh_token(
                token_id="tok-old",
                bearer_token="access_123",
            )


# ── invalidate_token ─────────────────────────────────────────────


class TestInvalidateToken:
    """invalidate_token sends DELETE to remove an approved token."""

    def test_returns_none(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).delete(...).thenReturn(httpx.Response(202))
        client = _make_sync_client(raw)
        result = client.invalidate_token(
            token_id="tok-1",
            bearer_token="access_123",
        )
        assert result is None

    @pytest.mark.asyncio()
    async def test_async_returns_none(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).delete(...).thenReturn(
            _async_future(httpx.Response(202)),
        )
        client = _make_async_client(raw)
        result = await client.invalidate_token(
            token_id="tok-1",
            bearer_token="access_123",
        )
        assert result is None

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
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).delete(...).thenReturn(httpx.Response(status_code))
        client = _make_sync_client(raw)
        with pytest.raises(exc_class):
            client.invalidate_token(
                token_id="tok-1",
                bearer_token="access_123",
            )


# ── acquire_approved_token ───────────────────────────────────────


class TestAcquireApprovedToken:
    """acquire_approved_token creates, polls, and returns approved token ID."""

    def test_returns_token_id_on_immediate_approval(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).post(...).thenReturn(
            httpx.Response(200, json=_future_pending_json()),
        )
        when(raw).get(...).thenReturn(
            httpx.Response(200, json={"status": "APPROVED"}),
        )
        client = _make_sync_client(raw)
        approved_id = client.acquire_approved_token(
            bearer_token="access_123",
            poll_interval=0.01,
        )
        assert approved_id == _SAMPLE_TOKEN_ID

    def test_polls_until_approved(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).post(...).thenReturn(
            httpx.Response(200, json=_future_pending_json()),
        )
        when(raw).get(...).thenReturn(
            httpx.Response(200, json={"status": "PENDING"}),
        ).thenReturn(
            httpx.Response(200, json={"status": "PENDING"}),
        ).thenReturn(
            httpx.Response(200, json={"status": "APPROVED"}),
        )
        client = _make_sync_client(raw)
        approved_id = client.acquire_approved_token(
            bearer_token="access_123",
            poll_interval=0.01,
        )
        assert approved_id == _SAMPLE_TOKEN_ID

    def test_raises_on_rejection(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).post(...).thenReturn(
            httpx.Response(200, json=_future_pending_json()),
        )
        when(raw).get(...).thenReturn(
            httpx.Response(200, json={"status": "INVALIDATED"}),
        )
        client = _make_sync_client(raw)
        with pytest.raises(TwoFactorError, match="rejected"):
            client.acquire_approved_token(
                bearer_token="access_123",
                poll_interval=0.01,
            )

    def test_raises_on_token_expiry(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        expired_json = {**_sample_token_json(), "exp": int(time.time()) - 10}
        when(raw).post(...).thenReturn(
            httpx.Response(200, json=expired_json),
        )
        client = _make_sync_client(raw)
        with pytest.raises(TwoFactorError, match="expired"):
            client.acquire_approved_token(
                bearer_token="access_123",
                poll_interval=0.01,
            )

    def test_raises_on_timeout(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).post(...).thenReturn(
            httpx.Response(200, json=_future_pending_json()),
        )
        when(raw).get(...).thenReturn(
            httpx.Response(200, json={"status": "PENDING"}),
        )
        client = _make_sync_client(raw)
        with pytest.raises(TwoFactorError, match="timed out"):
            client.acquire_approved_token(
                bearer_token="access_123",
                poll_interval=0.01,
                timeout=0.02,
            )

    def test_raises_on_missing_token_id(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        no_id_json = {
            key: val for key, val in _future_pending_json().items() if key != "id"
        }
        when(raw).post(...).thenReturn(
            httpx.Response(200, json=no_id_json),
        )
        client = _make_sync_client(raw)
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
        raw = cast(httpx.Client, mock(httpx.Client))
        client = _make_sync_client(raw)
        with pytest.raises(TwoFactorError, match=match):
            client.acquire_approved_token(
                bearer_token="access_123",
                poll_interval=interval,
                timeout=tout,
            )

    def test_raises_on_418_during_acquire(self) -> None:
        raw = cast(httpx.Client, mock(httpx.Client))
        when(raw).post(...).thenReturn(
            httpx.Response(418, json=_approval_required_json()),
        )
        client = _make_sync_client(raw)
        with pytest.raises(TwoFactorError, match="requires approval"):
            client.acquire_approved_token(
                bearer_token="access_123",
                poll_interval=0.01,
            )

    # ── Async variants ───────────────────────────────────────────

    @pytest.mark.asyncio()
    async def test_async_returns_token_id_on_approval(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).post(...).thenReturn(
            _async_future(httpx.Response(200, json=_future_pending_json())),
        )
        when(raw).get(...).thenReturn(
            _async_future(httpx.Response(200, json={"status": "APPROVED"})),
        )
        client = _make_async_client(raw)
        approved_id = await client.acquire_approved_token(
            bearer_token="access_123",
            poll_interval=0.01,
        )
        assert approved_id == _SAMPLE_TOKEN_ID

    @pytest.mark.asyncio()
    async def test_async_polls_until_approved(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).post(...).thenReturn(
            _async_future(httpx.Response(200, json=_future_pending_json())),
        )
        when(raw).get(...).thenReturn(
            _async_future(httpx.Response(200, json={"status": "PENDING"})),
        ).thenReturn(
            _async_future(httpx.Response(200, json={"status": "PENDING"})),
        ).thenReturn(
            _async_future(httpx.Response(200, json={"status": "APPROVED"})),
        )
        client = _make_async_client(raw)
        approved_id = await client.acquire_approved_token(
            bearer_token="access_123",
            poll_interval=0.01,
        )
        assert approved_id == _SAMPLE_TOKEN_ID

    @pytest.mark.asyncio()
    async def test_async_raises_on_rejection(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).post(...).thenReturn(
            _async_future(httpx.Response(200, json=_future_pending_json())),
        )
        when(raw).get(...).thenReturn(
            _async_future(httpx.Response(200, json={"status": "INVALIDATED"})),
        )
        client = _make_async_client(raw)
        with pytest.raises(TwoFactorError, match="rejected"):
            await client.acquire_approved_token(
                bearer_token="access_123",
                poll_interval=0.01,
            )

    @pytest.mark.asyncio()
    async def test_async_raises_on_token_expiry(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        expired_json = {**_sample_token_json(), "exp": int(time.time()) - 10}
        when(raw).post(...).thenReturn(
            _async_future(httpx.Response(200, json=expired_json)),
        )
        client = _make_async_client(raw)
        with pytest.raises(TwoFactorError, match="expired"):
            await client.acquire_approved_token(
                bearer_token="access_123",
                poll_interval=0.01,
            )

    @pytest.mark.asyncio()
    async def test_async_raises_on_timeout(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).post(...).thenReturn(
            _async_future(httpx.Response(200, json=_future_pending_json())),
        )
        when(raw).get(...).thenReturn(
            _async_future(httpx.Response(200, json={"status": "PENDING"})),
        )
        client = _make_async_client(raw)
        with pytest.raises(TwoFactorError, match="timed out"):
            await client.acquire_approved_token(
                bearer_token="access_123",
                poll_interval=0.01,
                timeout=0.02,
            )

    @pytest.mark.asyncio()
    async def test_async_raises_on_missing_token_id(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        no_id_json = {
            key: val for key, val in _future_pending_json().items() if key != "id"
        }
        when(raw).post(...).thenReturn(
            _async_future(httpx.Response(200, json=no_id_json)),
        )
        client = _make_async_client(raw)
        with pytest.raises(TwoFactorError, match="no token ID"):
            await client.acquire_approved_token(
                bearer_token="access_123",
                poll_interval=0.01,
            )

    @pytest.mark.asyncio()
    async def test_async_raises_on_418_during_acquire(self) -> None:
        raw = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw).post(...).thenReturn(
            _async_future(httpx.Response(418, json=_approval_required_json())),
        )
        client = _make_async_client(raw)
        with pytest.raises(TwoFactorError, match="requires approval"):
            await client.acquire_approved_token(
                bearer_token="access_123",
                poll_interval=0.01,
            )


# ── get_token ────────────────────────────────────────────────────

_BASE_URL = "https://api.example.com"
_GET_TOKEN_URL = f"{_BASE_URL}{TOKEN_SERVICE_BASE}/{_SAMPLE_TOKEN_ID}"
_TOKEN_INFO_URL = f"{_BASE_URL}{TOKEN_SERVICE_BASE}/token-info"
_BEARER_AUTH_HEADER: Final = MappingProxyType({"Authorization": "Bearer tok"})


def _make_sync_client_with_bearer(
    raw_httpx: httpx.Client,
    raw_bearer: httpx.Client,
) -> TwoFactorClient:
    from smartbroker_plus_api._transport._bearer_http_client import BearerHttpClient

    bearer = BearerHttpClient(client=raw_bearer, bearer_token="tok")
    return TwoFactorClient(
        client=raw_httpx,
        token_service_base=TOKEN_SERVICE_BASE,
        base_url=_BASE_URL,
        bearer_client=bearer,
    )


def _make_async_client_with_bearer(
    raw_httpx: httpx.AsyncClient,
    raw_bearer: httpx.AsyncClient,
) -> AsyncTwoFactorClient:
    from smartbroker_plus_api._transport._bearer_http_client import (
        AsyncBearerHttpClient,
    )

    bearer = AsyncBearerHttpClient(client=raw_bearer, bearer_token="tok")
    return AsyncTwoFactorClient(
        client=raw_httpx,
        token_service_base=TOKEN_SERVICE_BASE,
        base_url=_BASE_URL,
        bearer_client=bearer,
    )


class TestGetToken:
    """get_token fetches a token by ID from GET /{tokenId}."""

    def test_returns_token_on_200(self) -> None:
        raw_httpx = cast(httpx.Client, mock(httpx.Client))
        raw_bearer = cast(httpx.Client, mock(httpx.Client))
        when(raw_bearer).request(...).thenReturn(
            httpx.Response(200, json=_sample_token_json()),
        )
        client = _make_sync_client_with_bearer(raw_httpx, raw_bearer)
        token = client.get_token(token_id=_SAMPLE_TOKEN_ID, bearer_token="tok")
        assert isinstance(token, Token)
        assert token.id == _SAMPLE_TOKEN_ID

    def test_returns_none_on_404(self) -> None:
        raw_httpx = cast(httpx.Client, mock(httpx.Client))
        raw_bearer = cast(httpx.Client, mock(httpx.Client))
        when(raw_bearer).request(...).thenReturn(
            httpx.Response(404, json={"status": 404, "title": "Not Found"}),
        )
        client = _make_sync_client_with_bearer(raw_httpx, raw_bearer)
        result = client.get_token(token_id=_SAMPLE_TOKEN_ID, bearer_token="tok")
        assert result is None

    def test_raises_on_403(self) -> None:
        raw_httpx = cast(httpx.Client, mock(httpx.Client))
        raw_bearer = cast(httpx.Client, mock(httpx.Client))
        when(raw_bearer).request(...).thenReturn(
            httpx.Response(403, json={"status": 403, "title": "Forbidden"}),
        )
        client = _make_sync_client_with_bearer(raw_httpx, raw_bearer)
        with pytest.raises(AuthorizationError):
            client.get_token(token_id=_SAMPLE_TOKEN_ID, bearer_token="tok")

    @pytest.mark.asyncio()
    async def test_async_returns_token_on_200(self) -> None:
        from tests.transport.conftest import async_future

        raw_httpx = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        raw_bearer = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw_bearer).request(...).thenReturn(
            async_future(httpx.Response(200, json=_sample_token_json())),
        )
        client = _make_async_client_with_bearer(raw_httpx, raw_bearer)
        token = await client.get_token(token_id=_SAMPLE_TOKEN_ID, bearer_token="tok")
        assert isinstance(token, Token)
        assert token.id == _SAMPLE_TOKEN_ID

    @pytest.mark.asyncio()
    async def test_async_returns_none_on_404(self) -> None:
        from tests.transport.conftest import async_future

        raw_httpx = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        raw_bearer = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw_bearer).request(...).thenReturn(
            async_future(
                httpx.Response(404, json={"status": 404, "title": "Not Found"})
            ),
        )
        client = _make_async_client_with_bearer(raw_httpx, raw_bearer)
        result = await client.get_token(token_id=_SAMPLE_TOKEN_ID, bearer_token="tok")
        assert result is None

    def test_calls_correct_url_and_headers(self) -> None:
        raw_httpx = cast(httpx.Client, mock(httpx.Client))
        raw_bearer = cast(httpx.Client, mock(httpx.Client))
        when(raw_bearer).request(...).thenReturn(
            httpx.Response(200, json=_sample_token_json()),
        )
        client = _make_sync_client_with_bearer(raw_httpx, raw_bearer)
        client.get_token(token_id=_SAMPLE_TOKEN_ID, bearer_token="tok")
        verify(raw_bearer).request(
            "GET",
            _GET_TOKEN_URL,
            headers=_BEARER_AUTH_HEADER,
            params=None,
        )

    @pytest.mark.asyncio()
    async def test_async_calls_correct_url_and_headers(self) -> None:
        from tests.transport.conftest import async_future

        raw_httpx = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        raw_bearer = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw_bearer).request(...).thenReturn(
            async_future(httpx.Response(200, json=_sample_token_json())),
        )
        client = _make_async_client_with_bearer(raw_httpx, raw_bearer)
        await client.get_token(token_id=_SAMPLE_TOKEN_ID, bearer_token="tok")
        verify(raw_bearer).request(
            "GET",
            _GET_TOKEN_URL,
            headers=_BEARER_AUTH_HEADER,
            params=None,
        )

    def test_raises_validation_error_on_unsafe_token_id(self) -> None:
        raw_httpx = cast(httpx.Client, mock(httpx.Client))
        raw_bearer = cast(httpx.Client, mock(httpx.Client))
        client = _make_sync_client_with_bearer(raw_httpx, raw_bearer)
        with pytest.raises(ValueError):
            client.get_token(token_id="../../../etc/passwd", bearer_token="tok")


# ── is_token_valid ───────────────────────────────────────────────


class TestIsTokenValid:
    """is_token_valid checks X-2FA-TOKEN validity via GET /token-info."""

    def test_returns_true_on_200(self) -> None:
        raw_httpx = cast(httpx.Client, mock(httpx.Client))
        raw_bearer = cast(httpx.Client, mock(httpx.Client))
        when(raw_httpx).get(...).thenReturn(httpx.Response(200))
        client = _make_sync_client_with_bearer(raw_httpx, raw_bearer)
        assert client.is_token_valid("2fa-tok", "bearer-tok") is True

    def test_returns_false_on_401(self) -> None:
        raw_httpx = cast(httpx.Client, mock(httpx.Client))
        raw_bearer = cast(httpx.Client, mock(httpx.Client))
        when(raw_httpx).get(...).thenReturn(httpx.Response(401))
        client = _make_sync_client_with_bearer(raw_httpx, raw_bearer)
        assert client.is_token_valid("2fa-tok", "bearer-tok") is False

    def test_raises_on_403(self) -> None:
        raw_httpx = cast(httpx.Client, mock(httpx.Client))
        raw_bearer = cast(httpx.Client, mock(httpx.Client))
        when(raw_httpx).get(...).thenReturn(httpx.Response(403))
        client = _make_sync_client_with_bearer(raw_httpx, raw_bearer)
        with pytest.raises(AuthorizationError):
            client.is_token_valid("2fa-tok", "bearer-tok")

    def test_raises_on_500(self) -> None:
        raw_httpx = cast(httpx.Client, mock(httpx.Client))
        raw_bearer = cast(httpx.Client, mock(httpx.Client))
        when(raw_httpx).get(...).thenReturn(httpx.Response(500))
        client = _make_sync_client_with_bearer(raw_httpx, raw_bearer)
        with pytest.raises(ServerError):
            client.is_token_valid("2fa-tok", "bearer-tok")

    @pytest.mark.asyncio()
    async def test_async_returns_true_on_200(self) -> None:
        from tests.transport.conftest import async_future

        raw_httpx = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        raw_bearer = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw_httpx).get(...).thenReturn(async_future(httpx.Response(200)))
        client = _make_async_client_with_bearer(raw_httpx, raw_bearer)
        assert await client.is_token_valid("2fa-tok", "bearer-tok") is True

    @pytest.mark.asyncio()
    async def test_async_returns_false_on_401(self) -> None:
        from tests.transport.conftest import async_future

        raw_httpx = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        raw_bearer = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw_httpx).get(...).thenReturn(async_future(httpx.Response(401)))
        client = _make_async_client_with_bearer(raw_httpx, raw_bearer)
        assert await client.is_token_valid("2fa-tok", "bearer-tok") is False

    def test_calls_correct_url_and_headers(self) -> None:
        raw_httpx = cast(httpx.Client, mock(httpx.Client))
        raw_bearer = cast(httpx.Client, mock(httpx.Client))
        when(raw_httpx).get(...).thenReturn(httpx.Response(200))
        client = _make_sync_client_with_bearer(raw_httpx, raw_bearer)
        client.is_token_valid("2fa-tok", "bearer-tok")
        verify(raw_httpx).get(
            _TOKEN_INFO_URL,
            headers={
                "Authorization": "Bearer bearer-tok",
                "X-2FA-TOKEN": "2fa-tok",
            },
        )

    @pytest.mark.asyncio()
    async def test_async_calls_correct_url_and_headers(self) -> None:
        from tests.transport.conftest import async_future

        raw_httpx = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        raw_bearer = cast(httpx.AsyncClient, mock(httpx.AsyncClient))
        when(raw_httpx).get(...).thenReturn(async_future(httpx.Response(200)))
        client = _make_async_client_with_bearer(raw_httpx, raw_bearer)
        await client.is_token_valid("2fa-tok", "bearer-tok")
        verify(raw_httpx).get(
            _TOKEN_INFO_URL,
            headers={
                "Authorization": "Bearer bearer-tok",
                "X-2FA-TOKEN": "2fa-tok",
            },
        )
