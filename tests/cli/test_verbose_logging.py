"""End-to-end integration tests for CLI verbose logging.

Exercises the full vertical from ``configure_cli_logging`` through
``LoggingTransport`` into stderr output. Each test invokes a real
``SmartbrokerClient`` request against an ``httpx.MockTransport``, with
the verbosity tier configured by ``configure_cli_logging``, and asserts
the exact wire-dump shape required by the slice's acceptance criteria.

Stderr is captured via ``capsys`` (the handler attaches a fresh
``StreamHandler(sys.stderr)`` that capsys observes).
"""

from __future__ import annotations

import contextlib
import logging
import re
from collections.abc import Generator

import httpx
import pytest

from smartbroker_plus_sdk._cli._logging_setup import (
    _HANDLER_NAME,
    configure_cli_logging,
)
from smartbroker_plus_sdk._client import SmartbrokerClient
from smartbroker_plus_sdk._transport import _log_formatting as lf
from smartbroker_plus_sdk._transport._logging_transport import LoggingTransport

_PARENT = "smartbroker_plus_sdk"
_TRANSPORT_HTTP_TX = "smartbroker_plus_sdk._transport._http_transport"

# Locked heartbeat format (PRD #299):
# ``HTTP {METHOD} {path} -> {status} ({elapsed_ms} ms)``.
_HEARTBEAT_RE = re.compile(r"^HTTP GET \S+ -> \d+ \(\d+ ms\)$", re.MULTILINE)


@pytest.fixture(autouse=True)
def reset_loggers() -> Generator[None, None, None]:
    """Reset SDK loggers and module-level body limit between tests."""
    parent = logging.getLogger(_PARENT)
    saved_parent = parent.level
    saved_xport = logging.getLogger(_TRANSPORT_HTTP_TX).level
    for handler in list(parent.handlers):
        if getattr(handler, "name", None) == _HANDLER_NAME:
            parent.removeHandler(handler)
    yield
    for handler in list(parent.handlers):
        if getattr(handler, "name", None) == _HANDLER_NAME:
            parent.removeHandler(handler)
    parent.setLevel(saved_parent)
    logging.getLogger(_TRANSPORT_HTTP_TX).setLevel(saved_xport)
    lf.set_default_body_limit(lf.INTRINSIC_DEFAULT_BODY_LIMIT)


def _client_with_mock(handler: httpx.MockTransport) -> SmartbrokerClient:
    """Build a SmartbrokerClient whose owned httpx.Client routes through
    LoggingTransport(MockTransport)."""
    httpx_client = httpx.Client(
        base_url="http://test",
        transport=LoggingTransport(handler),
    )
    return SmartbrokerClient(
        base_url="http://test",
        token_url="http://test/token",
        api_key="k",
        httpx_client=httpx_client,
    )


def _seed_token(client: SmartbrokerClient) -> None:
    client.set_credentials(
        access_token="acc-123",
        refresh_token="ref-456",
        expires_in=3600,
    )


# ── -v prints concise lines only ─────────────────────────────────────────


class TestVerboseOneOnly:
    def test_only_concise_lines_no_wire_dump(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        configure_cli_logging(1)

        def respond(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json={"ok": True})

        client = _client_with_mock(httpx.MockTransport(respond))
        _seed_token(client)
        with contextlib.suppress(Exception):
            client.portfolios.get_portfolios()
        err = capsys.readouterr().err
        # Concise heartbeat line from _http_transport, locked format:
        # exactly one line per request with integer-ms latency.
        heartbeats = _HEARTBEAT_RE.findall(err)
        assert len(heartbeats) == 1, err
        match = re.search(r"HTTP GET (\S+) -> (\d+) \(\d+ ms\)", err)
        assert match is not None
        # Status pinned to the 200 the mock returns.
        assert match.group(2) == "200"
        # Wire-dump arrows are NOT present at -v.
        assert "--> GET" not in err
        assert "<-- " not in err
        assert "    headers:" not in err
        assert "    body:" not in err


# ── AC1 + AC2 (default truncation): -vv emits full wire dump ──────────────────


class TestVerboseTwo:
    def test_emits_request_and_response_dump_with_redaction(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        configure_cli_logging(2)

        def respond(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                headers={"Content-Type": "application/json"},
                json={"access_token": "secret-token", "ok": True},
            )

        client = _client_with_mock(httpx.MockTransport(respond))
        _seed_token(client)
        with contextlib.suppress(Exception):
            client.portfolios.get_portfolios()
        err = capsys.readouterr().err
        # Visual format markers.
        assert "--> GET " in err
        assert "<-- 200" in err
        assert "    headers:" in err
        assert "    body:" in err
        # Authorization header redacted.
        assert "acc-123" not in err
        assert "authorization: ***" in err.lower()
        # API key redacted.
        assert "x-api-key: ***" in err.lower()
        # Sensitive JSON key redacted in response.
        assert "secret-token" not in err
        assert '"access_token": "***"' in err

    def test_default_truncation_applies_to_long_body(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        configure_cli_logging(2)
        # Build a JSON body whose pretty-printed length exceeds 2000 chars.
        big_value = "x" * 3000

        def respond(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                headers={"Content-Type": "application/json"},
                json={"data": big_value},
            )

        client = _client_with_mock(httpx.MockTransport(respond))
        _seed_token(client)
        with contextlib.suppress(Exception):
            client.portfolios.get_portfolios()
        err = capsys.readouterr().err
        assert "(truncated," in err
        assert "bytes total)" in err


# ── -vvv removes truncation ──────────────────────────────────────────────


class TestVerboseThree:
    def test_no_truncation_at_vvv(self, capsys: pytest.CaptureFixture[str]) -> None:
        configure_cli_logging(3)
        big_value = "x" * 3000

        def respond(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                headers={"Content-Type": "application/json"},
                json={"data": big_value},
            )

        client = _client_with_mock(httpx.MockTransport(respond))
        _seed_token(client)
        with contextlib.suppress(Exception):
            client.portfolios.get_portfolios()
        err = capsys.readouterr().err
        assert "(truncated," not in err
        # Full payload reproduced.
        assert big_value in err


# ── SMARTBROKER_LOG_BODY_LIMIT env override ──────────────────────────────


class TestEnvVarOverride:
    def test_env_zero_means_unlimited_at_vv(
        self,
        capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("SMARTBROKER_LOG_BODY_LIMIT", "0")
        configure_cli_logging(2)
        big_value = "x" * 3000

        def respond(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                headers={"Content-Type": "application/json"},
                json={"data": big_value},
            )

        client = _client_with_mock(httpx.MockTransport(respond))
        _seed_token(client)
        with contextlib.suppress(Exception):
            client.portfolios.get_portfolios()
        err = capsys.readouterr().err
        assert "(truncated," not in err
        assert big_value in err

    def test_env_positive_int_overrides_default_at_vv(
        self,
        capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("SMARTBROKER_LOG_BODY_LIMIT", "100")
        configure_cli_logging(2)
        # Even at -vvv (which sets module default to None), the env var
        # still takes precedence per the resolver.
        big_value = "y" * 3000

        def respond(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                headers={"Content-Type": "application/json"},
                json={"data": big_value},
            )

        client = _client_with_mock(httpx.MockTransport(respond))
        _seed_token(client)
        with contextlib.suppress(Exception):
            client.portfolios.get_portfolios()
        err = capsys.readouterr().err
        assert "(truncated," in err

    def test_env_beats_vvv_module_default(
        self,
        capsys: pytest.CaptureFixture[str],
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        monkeypatch.setenv("SMARTBROKER_LOG_BODY_LIMIT", "100")
        configure_cli_logging(3)  # would normally unlimit
        big_value = "z" * 3000

        def respond(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                headers={"Content-Type": "application/json"},
                json={"data": big_value},
            )

        client = _client_with_mock(httpx.MockTransport(respond))
        _seed_token(client)
        with contextlib.suppress(Exception):
            client.portfolios.get_portfolios()
        err = capsys.readouterr().err
        assert "(truncated," in err


# ── empty bodies omit the body block ─────────────────────────────────────


class TestEmptyBodyOmission:
    def test_empty_response_omits_body_block(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        configure_cli_logging(2)

        def respond(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(204)

        client = _client_with_mock(httpx.MockTransport(respond))
        _seed_token(client)
        with contextlib.suppress(Exception):
            client.portfolios.get_portfolios()
        err = capsys.readouterr().err
        # Response dump line present but body block omitted.
        assert "<-- 204" in err
        # The arrow dump for response should not contain "body:" after
        # the "<-- 204" line.
        response_section = err.split("<-- 204", 1)[1]
        assert "    body:" not in response_section


# ── AC1: heartbeat emitted on HTTP-status failure ────────────────────────


class TestHeartbeatOnFailure:
    def test_heartbeat_emitted_for_4xx_response(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        configure_cli_logging(1)

        def respond(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(404, json={"detail": "not found"})

        client = _client_with_mock(httpx.MockTransport(respond))
        _seed_token(client)
        with contextlib.suppress(Exception):
            client.portfolios.get_portfolios()
        err = capsys.readouterr().err
        # Exactly one heartbeat line, with the 4xx status pinned.
        heartbeats = _HEARTBEAT_RE.findall(err)
        assert len(heartbeats) == 1, err
        match = re.search(r"HTTP GET \S+ -> (\d+) \(\d+ ms\)", err)
        assert match is not None
        assert match.group(1) == "404"
