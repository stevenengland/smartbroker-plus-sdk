"""Tests for ``LoggingTransport``.

Drives an inner ``httpx.MockTransport`` so we can assert wire-dump
records emitted via the standard logging machinery (``caplog``). Covers
DEBUG/INFO threshold, redaction, retry-per-call, and exception
suppression during formatting.
"""

from __future__ import annotations

import logging
from typing import Optional

import httpx
import pytest

from smartbroker_plus_sdk._transport import _log_formatting as lf
from smartbroker_plus_sdk._transport._auth_policy import ApiKeyBearerPolicy
from smartbroker_plus_sdk._transport._http_transport import HttpTransport
from smartbroker_plus_sdk._transport._logging_transport import LoggingTransport
from smartbroker_plus_sdk._transport._retry import RetryPolicy

_LOGGER_NAME = "smartbroker_plus_sdk._transport._logging_transport"


@pytest.fixture(autouse=True)
def reset_body_limit() -> None:
    lf.set_default_body_limit(lf.INTRINSIC_DEFAULT_BODY_LIMIT)


def _client_with(inner: httpx.MockTransport) -> httpx.Client:
    transport = LoggingTransport(inner)
    return httpx.Client(base_url="http://test", transport=transport)


def _ok_handler(
    payload: Optional[dict[str, object]] = None,
) -> httpx.MockTransport:
    body = {"ok": True} if payload is None else payload

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=body)

    return httpx.MockTransport(handler)


# ── Threshold ─────────────────────────────────────────────────────────────────


class TestLoggingThreshold:
    def test_no_records_at_info_level(self, caplog: pytest.LogCaptureFixture) -> None:
        client = _client_with(_ok_handler())
        with caplog.at_level(logging.INFO, logger=_LOGGER_NAME):
            client.get("/health")
        assert [r for r in caplog.records if r.name == _LOGGER_NAME] == []

    def test_records_at_debug_level(self, caplog: pytest.LogCaptureFixture) -> None:
        client = _client_with(_ok_handler())
        with caplog.at_level(logging.DEBUG, logger=_LOGGER_NAME):
            client.get("/health")
        relevant = [r.message for r in caplog.records if r.name == _LOGGER_NAME]
        # One request line and one response line.
        assert any(msg.startswith("--> GET ") for msg in relevant)
        assert any(msg.startswith("<-- 200 ") for msg in relevant)


# ── Redaction in emitted records ──────────────────────────────────────────────


class TestRedactionInRecords:
    def test_sensitive_request_headers_replaced(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        client = _client_with(_ok_handler())
        with caplog.at_level(logging.DEBUG, logger=_LOGGER_NAME):
            client.post(
                "/o/token",
                headers={
                    "X-API-KEY": "k",
                    "Authorization": "Bearer abc",
                },
                content=b"client_secret=shh",
                # use form headers so body is decoded
            )
        joined = "\n".join(r.message for r in caplog.records if r.name == _LOGGER_NAME)
        assert "Bearer abc" not in joined
        # httpx normalizes header names to lowercase on the request side.
        assert "x-api-key: ***" in joined.lower()
        assert "authorization: ***" in joined.lower()

    def test_sensitive_request_body_keys_replaced_in_form(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        client = _client_with(_ok_handler())
        with caplog.at_level(logging.DEBUG, logger=_LOGGER_NAME):
            client.post(
                "/o/token",
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                content=b"client_secret=shh&grant_type=refresh_token",
            )
        joined = "\n".join(r.message for r in caplog.records if r.name == _LOGGER_NAME)
        assert "shh" not in joined
        assert "client_secret=***" in joined

    def test_sensitive_response_body_keys_replaced_in_json(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        inner = _ok_handler({"access_token": "abc", "expires_in": 3600})
        client = _client_with(inner)
        with caplog.at_level(logging.DEBUG, logger=_LOGGER_NAME):
            client.get("/o/token-info")
        joined = "\n".join(r.message for r in caplog.records if r.name == _LOGGER_NAME)
        assert "abc" not in joined
        assert '"access_token": "***"' in joined


# ── Retry-per-attempt ─────────────────────────────────────────────────────────


class TestRetryProducesPerAttemptDump:
    def test_one_dump_pair_per_retry_attempt(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        attempts: list[int] = []

        def handler(_request: httpx.Request) -> httpx.Response:
            attempts.append(1)
            if len(attempts) < 3:
                return httpx.Response(503, json={"err": "down"})
            return httpx.Response(200, json={"ok": True})

        inner = httpx.MockTransport(handler)
        client = _client_with(inner)
        transport = HttpTransport(
            client=client,
            auth=ApiKeyBearerPolicy("k", "tok"),
            retry_policy=RetryPolicy(max_retries=3, base_delay=0, max_delay=0),
        )
        with caplog.at_level(logging.DEBUG, logger=_LOGGER_NAME):
            transport.request_void("GET", "/health")
        # Each attempt produces exactly one request and one response dump.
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
    def test_format_exception_does_not_propagate(
        self,
        caplog: pytest.LogCaptureFixture,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        # Force the request formatter to raise; the transport must still
        # return the underlying response unchanged.
        def boom(*_args: object, **_kwargs: object) -> str:
            raise RuntimeError("kaboom")

        # Patch the helper module the transport imports from so the
        # bound reference inside ``_emit_request`` raises.
        monkeypatch.setattr(
            "smartbroker_plus_sdk._transport._log_formatting.format_request_dump",
            boom,
        )
        client = _client_with(_ok_handler({"ok": True}))
        with caplog.at_level(logging.DEBUG, logger=_LOGGER_NAME):
            response = client.get("/health")
        assert response.status_code == 200
        assert response.json() == {"ok": True}


# ── Surface ──────────────────────────────────────────────────────────────────


class TestTransportSurface:
    def test_is_httpx_base_transport(self) -> None:
        inner = _ok_handler()
        wrapped = LoggingTransport(inner)
        assert isinstance(wrapped, httpx.BaseTransport)

    def test_inner_transport_called(self, caplog: pytest.LogCaptureFixture) -> None:
        captured: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            captured.append(request)
            return httpx.Response(204)

        inner = httpx.MockTransport(handler)
        client = _client_with(inner)
        with caplog.at_level(logging.DEBUG, logger=_LOGGER_NAME):
            client.delete("/resource/1")
        assert len(captured) == 1
        assert captured[0].method == "DELETE"


# ── Empty-body omission in records ────────────────────────────────────────────


class TestEmptyBodyOmittedInRecords:
    def test_empty_request_and_response_body_omits_body_block(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        def handler(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(204)

        inner = httpx.MockTransport(handler)
        client = _client_with(inner)
        with caplog.at_level(logging.DEBUG, logger=_LOGGER_NAME):
            client.get("/empty")
        for record in caplog.records:
            if record.name != _LOGGER_NAME:
                continue
            assert "    body:" not in record.message
