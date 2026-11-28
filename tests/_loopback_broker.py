"""Serve a :class:`tests._fake_broker.FakeBroker` over real HTTP on loopback.

The ``broker`` fixture reaches the network boundary by stubbing
``httpx.HTTPTransport`` in this process, which a child process never sees.
A test that runs ``sbplus`` in a fresh process points it at this server
instead: every request the child sends arrives here, is rebuilt as an
``httpx.Request`` and answered by the same broker, so routes, recorded
requests and the fail-closed teardown check work unchanged.

A request the broker refuses is answered ``500``; the broker has already
recorded it, and the ``broker`` fixture fails the test at teardown.
"""

from __future__ import annotations

import socketserver
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import TracebackType
from typing import Optional, cast

import httpx

from tests._fake_broker import (
    FakeBroker,
)

_HOST = "127.0.0.1"
_SERVER_ERROR = 500
_POLL_INTERVAL_S = 0.05
_HOP_HEADERS = frozenset(
    ("connection", "content-encoding", "content-length", "transfer-encoding")
)


class LoopbackBroker:
    """A loopback HTTP server answering every request with ``broker``.

    Use it as a context manager; :attr:`base_url` is valid inside it.

    Args:
        broker: The fake estate that answers each request.
    """

    def __init__(self, broker: FakeBroker) -> None:
        self._server = _Server(broker)
        self._thread = threading.Thread(
            target=self._server.serve_forever, args=(_POLL_INTERVAL_S,), daemon=True
        )

    @property
    def base_url(self) -> str:
        """The server's origin, ``http://127.0.0.1:<port>``, without a slash."""
        return f"http://{_HOST}:{self._server.server_port}"

    def __enter__(self) -> LoopbackBroker:
        self._thread.start()
        return self

    def __exit__(
        self,
        exc_type: Optional[type[BaseException]],
        exc: Optional[BaseException],
        traceback: Optional[TracebackType],
    ) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join()


class _Server(ThreadingHTTPServer):
    """``ThreadingHTTPServer`` without the reverse-DNS lookup in ``server_bind``.

    ``HTTPServer.server_bind`` calls ``socket.getfqdn()``, which stalls for
    seconds on macOS and Windows runners resolving ``127.0.0.1``.
    """

    daemon_threads = True

    def __init__(self, broker: FakeBroker) -> None:
        self.broker = broker
        super().__init__((_HOST, 0), _BrokerHandler)

    def server_bind(self) -> None:
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name = str(host)
        self.server_port = int(port)


class _BrokerHandler(BaseHTTPRequestHandler):
    """Rebuilds each request as an ``httpx.Request`` for the server's broker."""

    protocol_version = "HTTP/1.1"

    def do_GET(self) -> None:
        self._relay()

    def do_POST(self) -> None:
        self._relay()

    def do_PUT(self) -> None:
        self._relay()

    def do_PATCH(self) -> None:
        self._relay()

    def do_DELETE(self) -> None:
        self._relay()

    def log_message(self, format: str, *args: object) -> None:
        """Keep the server's access log off the test's stderr."""

    def _relay(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        request = httpx.Request(
            self.command,
            f"http://{self.headers.get('Host', _HOST)}{self.path}",
            headers=list(self.headers.items()),
            content=self.rfile.read(length),
        )
        try:
            response = cast(_Server, self.server).broker(request)
        except Exception:
            response = httpx.Response(_SERVER_ERROR)
        self._send(response)

    def _send(self, response: httpx.Response) -> None:
        body = response.read()
        self.send_response(response.status_code)
        for name, header_value in response.headers.items():
            if name.lower() not in _HOP_HEADERS:
                self.send_header(name, header_value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
