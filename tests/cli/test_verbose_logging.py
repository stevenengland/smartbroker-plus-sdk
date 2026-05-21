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
import socketserver
import threading
from collections.abc import Generator
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx
import pytest

from smartbroker_plus_sdk._cli._logging_setup import configure_cli_logging
from smartbroker_plus_sdk._client import SmartbrokerClient
from smartbroker_plus_sdk._logging import _HANDLER_NAME
from smartbroker_plus_sdk._transport import _log_formatting as lf
from smartbroker_plus_sdk._transport._logging_transport import LoggingTransport

_PARENT = "smartbroker_plus_sdk"
_TRANSPORT_HTTP_TX = "smartbroker_plus_sdk._transport._http_transport"
_HTTPX_LOGGER = "httpx"
_HTTPCORE_LOGGER = "httpcore"

# Locked heartbeat format (PRD #299):
# ``HTTP {METHOD} {path} -> {status} ({elapsed_ms} ms)``.
_HEARTBEAT_RE = re.compile(r"^HTTP GET \S+ -> \d+ \(\d+ ms\)$", re.MULTILINE)


@pytest.fixture(autouse=True)
def reset_loggers() -> Generator[None, None, None]:
    """Reset SDK + third-party loggers and the body limit between tests."""
    managed = [
        logging.getLogger(name)
        for name in (_PARENT, _TRANSPORT_HTTP_TX, _HTTPX_LOGGER, _HTTPCORE_LOGGER)
    ]
    saved_levels = {lg.name: lg.level for lg in managed}

    def _strip_handlers() -> None:
        for lg in managed:
            for handler in list(lg.handlers):
                if getattr(handler, "name", None) == _HANDLER_NAME:
                    lg.removeHandler(handler)

    _strip_handlers()
    yield
    _strip_handlers()
    for lg in managed:
        lg.setLevel(saved_levels[lg.name])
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

        def respond(_: httpx.Request) -> httpx.Response:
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


# ── -vv emits full wire dump (default truncation) ───────────────────────────


class TestVerboseTwo:
    def test_emits_request_and_response_dump_with_redaction(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        configure_cli_logging(2)

        def respond(_: httpx.Request) -> httpx.Response:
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

        def respond(_: httpx.Request) -> httpx.Response:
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

        def respond(_: httpx.Request) -> httpx.Response:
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

        def respond(_: httpx.Request) -> httpx.Response:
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

        def respond(_: httpx.Request) -> httpx.Response:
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

        def respond(_: httpx.Request) -> httpx.Response:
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

        def respond(_: httpx.Request) -> httpx.Response:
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


# ── heartbeat emitted on HTTP-status failure ─────────────────────────────


class TestHeartbeatOnFailure:
    def test_heartbeat_emitted_for_4xx_response(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        configure_cli_logging(1)

        def respond(_: httpx.Request) -> httpx.Response:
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


# ── -vvv enables third-party httpx / httpcore DEBUG loggers ──────────────
#
# These cases need a *real* HTTP round-trip: httpcore only emits records
# when its connection pool actually runs, which httpx.MockTransport bypasses
# entirely. A throwaway loopback server gives us genuine httpx + httpcore
# log activity to capture.


class _JsonOkHandler(BaseHTTPRequestHandler):
    """Loopback request handler: answers every GET with a 200 JSON body."""

    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:
        payload = b'{"ok": true}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


class _ListHandler(logging.Handler):
    """Logging handler that retains every record it receives."""

    def __init__(self) -> None:
        super().__init__(level=logging.DEBUG)
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


class _LoopbackServer(HTTPServer):
    """HTTPServer that skips the reverse-DNS lookup in ``server_bind``.

    Plain ``HTTPServer.server_bind`` calls ``socket.getfqdn()``, whose
    reverse-DNS resolution of ``127.0.0.1`` stalls for several seconds on
    macOS / Windows CI runners. The resolved name is irrelevant to these
    loopback tests.
    """

    def server_bind(self) -> None:
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name = str(host)
        self.server_port = int(port)


@contextlib.contextmanager
def _local_server() -> Generator[str, None, None]:
    """Run a throwaway loopback HTTP server; yield its base URL."""
    server = _LoopbackServer(("127.0.0.1", 0), _JsonOkHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()
        server.server_close()


@contextlib.contextmanager
def _capture(logger_name: str) -> Generator[_ListHandler, None, None]:
    """Attach a capturing handler to a named logger for the block."""
    logger = logging.getLogger(logger_name)
    handler = _ListHandler()
    logger.addHandler(handler)
    try:
        yield handler
    finally:
        logger.removeHandler(handler)


def _get_once(url: str) -> None:
    """Issue one real HTTP GET so httpx and httpcore actually run."""
    with httpx.Client() as client:
        client.get(url)


class TestThirdPartyLoggersAtVvv:
    def test_httpx_and_httpcore_records_reach_stderr_at_vvv(
        self, capsys: pytest.CaptureFixture[str]
    ) -> None:
        configure_cli_logging(3)
        with _local_server() as base_url:
            _get_once(base_url)
        err = capsys.readouterr().err
        # Third-party DEBUG records must reach the operator's stderr,
        # not merely have their logger levels raised.
        assert "HTTP Request:" in err  # httpx INFO request line
        assert "connect_tcp" in err  # httpcore connection-pool DEBUG
        # The level-raise is still asserted directly, so the
        # "loggers emit at DEBUG" coverage is retained.
        assert logging.getLogger(_HTTPX_LOGGER).level == logging.DEBUG
        assert logging.getLogger(_HTTPCORE_LOGGER).level == logging.DEBUG

    @pytest.mark.parametrize("tier", [0, 1, 2])
    def test_no_third_party_records_below_vvv(
        self, tier: int, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # tier 0 == "no flag, no env var": SBP_LOG must be absent.
        monkeypatch.delenv("SBP_LOG", raising=False)
        configure_cli_logging(tier)
        with (
            _local_server() as base_url,
            _capture(_HTTPX_LOGGER) as httpx_cap,
            _capture(_HTTPCORE_LOGGER) as httpcore_cap,
        ):
            _get_once(base_url)
        # Below -vvv the SDK leaves both loggers untouched, so the
        # same request emits nothing on either.
        assert httpx_cap.records == []
        assert httpcore_cap.records == []
        assert logging.getLogger(_HTTPX_LOGGER).level == logging.NOTSET
        assert logging.getLogger(_HTTPCORE_LOGGER).level == logging.NOTSET
