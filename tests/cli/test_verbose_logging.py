"""What ``sbplus -v`` / ``-vv`` / ``-vvv`` print to stderr about the wire.

``-v`` prints the concise per-request line, ``-vv`` the redacted request and
response dump, ``-vvv`` the same with whole bodies plus the ``httpx`` and
``httpcore`` records. ``SMARTBROKER_LOG_BODY_LIMIT`` overrides the tier's body
limit. A library consumer that lifts the documented loggers itself sees the
same dump without the CLI. A ``-vvv`` run lifts the process-global body limit
for good, so each one runs in a process of its own (``fresh_sbplus``).
"""

from __future__ import annotations

import contextlib
import logging
import re
import socketserver
import threading
from collections.abc import Generator, Iterator
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpcore
import httpx
import pytest
from mockito import when

from smartbroker_plus_sdk import SmartbrokerClient
from tests._fake_broker import (
    B2B,
    Answer,
    FakeBroker,
)
from tests._seeding import (
    CLIENT_SECRET,
    Seeder,
)
from tests._token_state import (
    EXPIRED,
)
from tests._wire_shapes import (
    portfolio_json,
)
from tests.cli._fresh_sbplus import (
    FreshSbplus,
)
from tests.cli._harness import (
    CliResult,
    Sbplus,
)

_PORTFOLIOS = f"{B2B}/portfolios"
_HEALTH = f"{B2B}/health"
_HTTPX = "httpx"
_HTTPCORE = "httpcore"
_PARENT = "smartbroker_plus_sdk"
_BODY_LIMIT_ENV = "SMARTBROKER_LOG_BODY_LIMIT"
_TRUNCATED = "(truncated,"
_BODY_BLOCK = "    body:"
_HEADERS_BLOCK = "    headers:"
_REQUEST_ARROW = "--> GET "
_RESPONSE_ARROW = "<-- "
_HTTPX_REQUEST_LINE = "HTTP Request:"
_HTTPCORE_CONNECT = "connect_tcp"
_LONG_NAME = "N" * 4000
_MEDIUM_NAME = "M" * 500
_JSON = "json"
_HEARTBEAT = re.compile(r"^HTTP GET (\S+) -> (\d+) \(\d+ ms\)$", re.MULTILINE)
_LIBRARY_API = "https://api.library.test"


def _list_portfolios(
    sbplus: Sbplus, *flags: str, env: dict[str, str] | None = None
) -> CliResult:
    result = sbplus(*flags, "-o", _JSON, "portfolios", "list", env=env)
    assert result.exit_code == 0, result.output
    return result


def _serve_portfolio_named(seed: Seeder, broker: FakeBroker, name: str) -> None:
    seed.credential()
    broker.on("GET", _PORTFOLIOS, json=[portfolio_json(portfolioName=name)])


class TestConciseLine:
    def test_v_prints_one_concise_line_and_no_wire_dump(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _serve_portfolio_named(seed, broker, "Depot")

        result = _list_portfolios(sbplus, "-v")

        assert _HEARTBEAT.findall(result.stderr) == [(_PORTFOLIOS, "200")]
        assert _REQUEST_ARROW not in result.stderr
        assert _RESPONSE_ARROW not in result.stderr
        assert _HEADERS_BLOCK not in result.stderr
        assert _BODY_BLOCK not in result.stderr

    def test_v_prints_the_concise_line_for_a_refused_request(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.credential()
        broker.on("GET", _PORTFOLIOS, status=404, json={"detail": "not found"})

        result = sbplus("-v", "-o", _JSON, "portfolios", "list")

        assert result.exit_code != 0
        assert _HEARTBEAT.findall(result.stderr) == [(_PORTFOLIOS, "404")]


class TestWireDump:
    def test_vv_dumps_both_directions_and_redacts_credentials(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        credential = seed.credential(token=EXPIRED)
        broker.on("GET", _PORTFOLIOS, json=[portfolio_json()])

        result = _list_portfolios(sbplus, "-vv")

        err = result.stderr
        assert _REQUEST_ARROW in err
        assert "<-- 200" in err
        assert _HEADERS_BLOCK in err
        assert _BODY_BLOCK in err
        assert "authorization: ***" in err
        assert "refresh_token=***" in err
        assert "client_secret=***" in err
        assert '"access_token": "***"' in err
        assert '"refresh_token": "***"' in err
        minted = broker.oauth.latest
        for secret in (
            credential.refresh_token,
            CLIENT_SECRET,
            minted.access_token,
            minted.refresh_token,
        ):
            assert secret not in err

    def test_vv_omits_the_body_block_of_empty_bodies(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.credential()
        broker.on("GET", _HEALTH, status=204)

        result = sbplus("-vv", "health", "check")

        assert result.exit_code == 0, result.output
        assert "<-- 204" in result.stderr
        assert _HEADERS_BLOCK in result.stderr
        assert _BODY_BLOCK not in result.stderr


class TestBodyLimitOverride:
    def test_the_tier_default_keeps_a_medium_body_whole(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _serve_portfolio_named(seed, broker, _MEDIUM_NAME)

        result = _list_portfolios(sbplus, "-vv")

        assert _MEDIUM_NAME in result.stderr
        assert _TRUNCATED not in result.stderr

    def test_a_positive_limit_truncates_below_the_tier_default(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _serve_portfolio_named(seed, broker, _MEDIUM_NAME)

        result = _list_portfolios(sbplus, "-vv", env={_BODY_LIMIT_ENV: "100"})

        assert _TRUNCATED in result.stderr
        assert _MEDIUM_NAME not in result.stderr

    def test_zero_lifts_the_limit_below_trace(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _serve_portfolio_named(seed, broker, _LONG_NAME)

        result = _list_portfolios(sbplus, "-vv", env={_BODY_LIMIT_ENV: "0"})

        assert _LONG_NAME in result.stderr
        assert _TRUNCATED not in result.stderr

    def test_a_non_integer_falls_back_to_the_debug_default(
        self, sbplus: Sbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        _serve_portfolio_named(seed, broker, _LONG_NAME)

        result = _list_portfolios(sbplus, "-vv", env={_BODY_LIMIT_ENV: "lots"})

        assert _TRUNCATED in result.stderr

    def test_a_non_integer_falls_back_to_the_unlimited_trace_default(
        self, fresh_sbplus: FreshSbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.credential(base_url=fresh_sbplus.base_url)
        broker.on("GET", _PORTFOLIOS, json=[portfolio_json(portfolioName=_LONG_NAME)])

        result = fresh_sbplus(
            "-vvv", "-o", _JSON, "portfolios", "list", env={_BODY_LIMIT_ENV: "lots"}
        )

        assert result.returncode == 0, result.stderr
        assert _LONG_NAME in result.stderr
        assert _TRUNCATED not in result.stderr


# ── -vvv routes the httpx / httpcore records to stderr ─────────────────────
#
# httpcore only logs while its connection pool runs. A ``-vvv`` run is a child
# process talking to the broker over loopback, so its pool is real. The
# in-process harness replaces the CLI's transport with the fake broker, so the
# route for the lower tiers relays the request through a real httpcore pool to
# a loopback server, inside the run, while the run's logging holds.


class _JsonOkHandler(BaseHTTPRequestHandler):
    """Loopback request handler: answers every GET with a portfolio list."""

    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:
        payload = httpx.Response(200, json=[portfolio_json()]).content
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format: str, *args: object) -> None:
        """Keep the loopback server's access log off the run's stderr."""


class _LoopbackServer(HTTPServer):
    """HTTPServer that skips the reverse-DNS lookup in ``server_bind``.

    Plain ``HTTPServer.server_bind`` calls ``socket.getfqdn()``, whose
    reverse-DNS resolution of ``127.0.0.1`` stalls for several seconds on
    macOS / Windows CI runners.
    """

    def server_bind(self) -> None:
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name = str(host)
        self.server_port = int(port)


@contextlib.contextmanager
def _loopback() -> Generator[str, None, None]:
    server = _LoopbackServer(("127.0.0.1", 0), _JsonOkHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/"
    finally:
        server.shutdown()
        server.server_close()


def _relay_to(url: str) -> Answer:
    def _answer(request: httpx.Request) -> httpx.Response:
        with httpcore.ConnectionPool() as pool:
            relayed = pool.request("GET", url)
        return httpx.Response(relayed.status, content=relayed.content)

    return _answer


class _ListHandler(logging.Handler):
    """Logging handler that retains every record it receives."""

    def __init__(self) -> None:
        super().__init__(level=logging.DEBUG)
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)


@pytest.fixture()
def relayed_portfolios(seed: Seeder, broker: FakeBroker) -> Iterator[None]:
    seed.credential()
    with _loopback() as url:
        broker.on("GET", _PORTFOLIOS, answer=_relay_to(url))
        yield


class TestThirdPartyRecords:
    def test_vvv_prints_httpx_and_httpcore_records(
        self, fresh_sbplus: FreshSbplus, seed: Seeder, broker: FakeBroker
    ) -> None:
        seed.credential(base_url=fresh_sbplus.base_url)
        broker.on("GET", _PORTFOLIOS, json=[portfolio_json()])

        result = fresh_sbplus("-vvv", "-o", _JSON, "portfolios", "list")

        assert result.returncode == 0, result.stderr
        assert _HTTPX_REQUEST_LINE in result.stderr
        assert _HTTPCORE_CONNECT in result.stderr

    @pytest.mark.parametrize("flags", [(), ("-v",), ("-vv",)])
    def test_lower_tiers_emit_no_httpx_or_httpcore_record(
        self, sbplus: Sbplus, relayed_portfolios: None, flags: tuple[str, ...]
    ) -> None:
        captured = _ListHandler()
        for name in (_HTTPX, _HTTPCORE):
            logging.getLogger(name).addHandler(captured)
        try:
            result = _list_portfolios(sbplus, *flags)
        finally:
            for name in (_HTTPX, _HTTPCORE):
                logging.getLogger(name).removeHandler(captured)

        assert captured.records == []
        assert _HTTPX_REQUEST_LINE not in result.stderr
        assert _HTTPCORE_CONNECT not in result.stderr


def test_a_library_client_emits_the_same_wire_dump_without_the_cli(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def _answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=[portfolio_json()], request=request)

    when(httpx.HTTPTransport).handle_request(...).thenAnswer(_answer)
    with SmartbrokerClient(
        base_url=_LIBRARY_API, token_url=f"{_LIBRARY_API}/token"
    ) as client:
        client.set_credentials("library-access-token", "library-refresh", 300)
        with caplog.at_level(logging.DEBUG, logger=_PARENT):
            client.portfolios.get_portfolios()

    messages = [record.getMessage() for record in caplog.records]
    assert f"HTTP GET {_PORTFOLIOS} -> 200" in " ".join(messages)
    dump = "\n".join(messages)
    assert f"{_REQUEST_ARROW}{_LIBRARY_API}{_PORTFOLIOS}" in dump
    assert "authorization: ***" in dump
    assert "<-- 200 OK" in dump
    assert '"portfolioName": "Test Portfolio"' in dump
    assert "library-access-token" not in dump
