"""Tests for ``AsyncLoggingTransport`` and its wiring into ``AsyncSmartbrokerClient``.

Drives an inner ``httpx.MockTransport`` so we can assert wire-dump records
emitted via the standard logging machinery (``caplog``). Covers DEBUG/INFO
threshold, redaction, retry-per-call, and exception suppression during
formatting.  Also verifies that ``AsyncSmartbrokerClient`` wraps the owned
``httpx.AsyncClient`` with ``AsyncLoggingTransport`` and leaves user-supplied
clients untouched.
"""

from __future__ import annotations

import logging
from typing import Optional

import httpx
import pytest

from smartbroker_plus_sdk._transport import _log_formatting as lf
from smartbroker_plus_sdk._transport._auth_policy import AsyncApiKeyBearerPolicy
from smartbroker_plus_sdk._transport._http_transport import AsyncHttpTransport
from smartbroker_plus_sdk._transport._logging_transport_async import (
    AsyncLoggingTransport,
)
from smartbroker_plus_sdk._transport._retry import RetryPolicy
from smartbroker_plus_sdk._client import AsyncSmartbrokerClient

_LOGGER_NAME = "smartbroker_plus_sdk._transport._logging_transport_async"

_BASE_URL = "https://api.example.com"
_TOKEN_URL = "https://auth.example.com/token"


@pytest.fixture(autouse=True)
def reset_body_limit() -> None:
    lf.set_default_body_limit(lf.INTRINSIC_DEFAULT_BODY_LIMIT)


def _ok_handler(
    payload: Optional[dict[str, object]] = None,
) -> httpx.MockTransport:
    body = {"ok": True} if payload is None else payload

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=body)

    return httpx.MockTransport(handler)


def _async_client_with(inner: httpx.MockTransport) -> httpx.AsyncClient:
    transport = AsyncLoggingTransport(inner)
    return httpx.AsyncClient(base_url="http://test", transport=transport)


def _internal_transport(client: httpx.AsyncClient) -> object:
    return getattr(client, "_transport")


# ── Threshold ──────────────────────────────────────────────────────────────────


class TestLoggingThreshold:
    @pytest.mark.asyncio()
    async def test_no_records_at_info_level(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        async with _async_client_with(_ok_handler()) as client:
            with caplog.at_level(logging.INFO, logger=_LOGGER_NAME):
                await client.get("/health")
        assert [r for r in caplog.records if r.name == _LOGGER_NAME] == []

    @pytest.mark.asyncio()
    async def test_records_at_debug_level(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        async with _async_client_with(_ok_handler()) as client:
            with caplog.at_level(logging.DEBUG, logger=_LOGGER_NAME):
                await client.get("/health")
        relevant = [r.message for r in caplog.records if r.name == _LOGGER_NAME]
        assert any(msg.startswith("--> GET ") for msg in relevant)
        assert any(msg.startswith("<-- 200 ") for msg in relevant)


# ── Redaction in emitted records ───────────────────────────────────────────────


class TestRedactionInRecords:
    @pytest.mark.asyncio()
    async def test_sensitive_request_headers_replaced(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        async with _async_client_with(_ok_handler()) as client:
            with caplog.at_level(logging.DEBUG, logger=_LOGGER_NAME):
                await client.post(
                    "/o/token",
                    headers={
                        "X-API-KEY": "k",
                        "Authorization": "Bearer abc",
                    },
                    content=b"client_secret=shh",
                )
        joined = "\n".join(r.message for r in caplog.records if r.name == _LOGGER_NAME)
        assert "Bearer abc" not in joined
        assert "x-api-key: ***" in joined.lower()
        assert "authorization: ***" in joined.lower()

    @pytest.mark.asyncio()
    async def test_sensitive_request_body_keys_replaced_in_form(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        async with _async_client_with(_ok_handler()) as client:
            with caplog.at_level(logging.DEBUG, logger=_LOGGER_NAME):
                await client.post(
                    "/o/token",
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                    content=b"client_secret=shh&grant_type=refresh_token",
                )
        joined = "\n".join(r.message for r in caplog.records if r.name == _LOGGER_NAME)
        assert "shh" not in joined
        assert "client_secret=***" in joined

    @pytest.mark.asyncio()
    async def test_sensitive_response_body_keys_replaced_in_json(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        inner = _ok_handler({"access_token": "abc", "expires_in": 3600})
        async with _async_client_with(inner) as client:
            with caplog.at_level(logging.DEBUG, logger=_LOGGER_NAME):
                await client.get("/o/token-info")
        joined = "\n".join(r.message for r in caplog.records if r.name == _LOGGER_NAME)
        assert "abc" not in joined
        assert '"access_token": "***"' in joined


# ── Retry-per-attempt ──────────────────────────────────────────────────────────


class TestRetryProducesPerAttemptDump:
    @pytest.mark.asyncio()
    async def test_one_dump_pair_per_retry_attempt(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        attempts: list[int] = []

        def handler(_request: httpx.Request) -> httpx.Response:
            attempts.append(1)
            if len(attempts) < 3:
                return httpx.Response(503, json={"err": "down"})
            return httpx.Response(200, json={"ok": True})

        inner = httpx.MockTransport(handler)
        transport = AsyncLoggingTransport(inner)
        async_client = httpx.AsyncClient(base_url="http://test", transport=transport)
        http = AsyncHttpTransport(
            client=async_client,
            auth=AsyncApiKeyBearerPolicy("k", "tok"),
            retry_policy=RetryPolicy(max_retries=3, base_delay=0, max_delay=0),
        )
        with caplog.at_level(logging.DEBUG, logger=_LOGGER_NAME):
            await http.request_void("GET", "/health")
        await async_client.aclose()

        request_lines = [
            r
            for r in caplog.records
            if r.name == _LOGGER_NAME and r.message.startswith("--> GET ")
        ]
        response_lines = [
            r
            for r in caplog.records
            if r.name == _LOGGER_NAME and r.message.startswith("<-- ")
        ]
        assert len(request_lines) == 3
        assert len(response_lines) == 3


# ── Formatting failure suppression ────────────────────────────────────────────


class TestFormattingFailureSuppressed:
    @pytest.mark.asyncio()
    async def test_format_exception_does_not_propagate(
        self,
        caplog: pytest.LogCaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        def boom(*_args: object, **_kwargs: object) -> str:
            raise RuntimeError("kaboom")

        monkeypatch.setattr(
            "smartbroker_plus_sdk._transport._log_formatting.format_request_dump",
            boom,
        )
        async with _async_client_with(_ok_handler({"ok": True})) as client:
            with caplog.at_level(logging.DEBUG, logger=_LOGGER_NAME):
                response = await client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"ok": True}


# ── Wiring into AsyncSmartbrokerClient ────────────────────────────────────────


class TestOwnedAsyncClientWrap:
    def test_owned_async_client_uses_logging_transport(self) -> None:
        client = AsyncSmartbrokerClient(
            base_url=_BASE_URL,
            token_url=_TOKEN_URL,
        )
        transport = _internal_transport(client._httpx)
        assert isinstance(transport, AsyncLoggingTransport)


class TestUserSuppliedAsyncClientUnwrapped:
    def test_user_async_client_transport_not_replaced(self) -> None:
        sentinel = httpx.AsyncHTTPTransport()
        user_client = httpx.AsyncClient(transport=sentinel)
        AsyncSmartbrokerClient(
            base_url=_BASE_URL,
            token_url=_TOKEN_URL,
            httpx_client=user_client,
        )
        assert _internal_transport(user_client) is sentinel
