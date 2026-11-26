"""Unit tests for the HTTP heartbeat line emitted by the transport layer.

Exercises the concise ``HTTP {METHOD} {path} -> {status} ({elapsed_ms} ms)``
line that ``HttpTransport._send`` and ``AsyncHttpTransport._send``
log at DEBUG level. Verifies the path-only rule (no scheme, host, query
or fragment) and the integer-millisecond latency formatting.
"""

from __future__ import annotations

import logging
import re

import httpx
import pytest

from smartbroker_plus_sdk._transport._auth_policy import (
    AsyncBearerOnlyPolicy,
    BearerOnlyPolicy,
)
from smartbroker_plus_sdk._transport._http_transport import (
    AsyncHttpTransport,
    HttpTransport,
)

_TRANSPORT_LOGGER = "smartbroker_plus_sdk._transport._http_transport"
_HEARTBEAT_RE = re.compile(r"^HTTP GET /portfolios -> 200 \(\d+ ms\)$")


def _ok(_: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"ok": True})


def _heartbeat_lines(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        rec.getMessage()
        for rec in caplog.records
        if rec.name == _TRANSPORT_LOGGER
        and rec.getMessage().startswith("HTTP GET ")
        and " -> " in rec.getMessage()
    ]


def _assert_path_only(line: str) -> None:
    assert _HEARTBEAT_RE.match(line), line
    # Path-only rule: no scheme, host, query or fragment leaks in.
    assert "http://" not in line
    assert "test" not in line
    assert "expand" not in line
    assert "?" not in line


def test_sync_heartbeat_path_only_and_integer_ms(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The sync heartbeat carries request.url.path only and integer ms."""
    client = httpx.Client(base_url="http://test", transport=httpx.MockTransport(_ok))
    transport = HttpTransport(client, BearerOnlyPolicy("bearer"))

    with caplog.at_level(logging.DEBUG, logger=_TRANSPORT_LOGGER):
        transport.request_raw("GET", "/portfolios?expand=positions&page=2")
    client.close()

    lines = _heartbeat_lines(caplog)
    assert len(lines) == 1
    _assert_path_only(lines[0])


@pytest.mark.asyncio()
async def test_async_heartbeat_path_only_and_integer_ms(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The async heartbeat carries request.url.path only and integer ms."""
    client = httpx.AsyncClient(
        base_url="http://test", transport=httpx.MockTransport(_ok)
    )
    transport = AsyncHttpTransport(client, AsyncBearerOnlyPolicy("bearer"))

    with caplog.at_level(logging.DEBUG, logger=_TRANSPORT_LOGGER):
        await transport.request_raw("GET", "/portfolios?expand=positions&page=2")
    await client.aclose()

    lines = _heartbeat_lines(caplog)
    assert len(lines) == 1
    _assert_path_only(lines[0])
